"""Step 4: normalize, aggregate and publish static files, nationwide.

Reads every region staged under staged/{id}/ (each produced by `hospitals`/`discover`/`ingest`
for a config/metros/*.yaml region) and unions them into one dataset, deduped by hospital CCN and
by source file_id (a hospital ingested under two region configs — e.g. Rush University is in both
`chicago` and `illinois` — must not be counted twice).

Inputs: staged/*/charges/*.parquet, mrf_index.parquet, hospitals.parquet,
config/payers.yaml, config/services.yaml.

Outputs (static site; `data/` files go to gs://{site}/data/, packs and the manifest to the bucket root):
  out/data/hospitals.json        every hospital: map pins and source info
  out/data/index.json            services + synonyms (small; loaded first)
  out/data/codes.json            every code with a price: [type, code, description, hospitals]
  out/data/zips.json             every US ZIP code center (Census), for "distance from ZIP"
  out/data/zip3.json             one centroid per 3-digit ZIP prefix, for deciding which nearby
                                  ZIP3s the frontend needs prices for
  out/data/meta.json             map bounds, data dates
  out/pack/{cpt,hcpcs,core}/     prices per ZIP3, one slice per code or service (see pack.py)
  out/pack/meta/                 description, category and slice locations per code and service
  out/manifest/packs.json        which pack and metadata files make up this build

Each region's row-level dataset (staged/{id}/rates/{file_id}.parquet, the open download) is
still written per region, since ingest fetches per-region raw files; the union step below just
dedupes by file_id when reading them back for aggregation.

Every price in the output is a published number (or a median/min/max of published
numbers). Nothing is estimated. Medicare benchmarks are what Medicare actually paid
(CMS Medicare Inpatient Hospitals by Provider and Service), where CMS reports them.
"""

import csv
import datetime
import hashlib
import inspect
import json
import re
import shutil
import time
from pathlib import Path

import duckdb
import pyarrow.parquet as pq
import yaml

from . import pack, paths, resources, sites
from .hospitals import fetch_zcta_gazetteer
from .metro import closed_ccns
from .ingest import file_id

PUBLIC_CODE_TYPES = ("CPT", "HCPCS", "MS-DRG", "APR-DRG")
# Payer/plan names for what a hospital charges someone with no contract: usually 100% of list
# price. Listed in the same file as negotiated rates, but it is not one, so it stays out of the
# negotiated statistics (it dragged "typical" up to the list price). It is not discarded: it is
# published separately, per insurer, as `non_contracted`.
NON_CONTRACTED_RE = "(?i)non.?contract|non.?negotiat|out.?of.?network|uninsured|self.?pay"
# A payer line that is just "Self Pay" / "Uninsured" is the hospital's cash price, not what a plan with no
# contract is charged. Where the cash column is empty it stands in for it (MacNeal publishes cash only this way).
SELF_PAY_RE = "(?i)^\\s*(self.?pay|uninsured)\\s*$"
# Dollar amounts that are not dollar prices, found by reading real files by hand (see docs/data-quality.md):
# - a "dollar" under $10 on an item listed at more than 20x that is a multiplier of the Medicare rate ("1.05" with
#   the note "105% of Medicare") or a fraction of billed charges (0.62), not a price (Ohio State, UI Health, ...);
# - a "dollar" over 100x the item's own list price (and at least $10,000) is a unit or entry error in the file
#   (Mercy lists $1,791,901.44 for a stent listed at $2,228);
# - a CPT code at $1,000,000 or more needs no list price to be wrong: Mercy's knee replacement and delivery carry
#   $4,036,081 on rows with no list price at all (found by `pipeline qa`). HCPCS is exempt (a few gene therapies cost that).
# Such a row falls back to the file's median_amount where there is one, else it prices nothing.
IMPLAUSIBLE_DOLLAR = (
    "coalesce("
    "(negotiated_dollar < 10 and coalesce(nullif(gross, 0), nullif(cash, 0)) > 20 * negotiated_dollar) or "
    "(negotiated_dollar < 5 and gross is null and cash is null and max >= 500 and max > 20 * negotiated_dollar) or "
    "(code_type in ('CPT', 'MS-DRG', 'APR-DRG') and negotiated_dollar <= 100 and methodology = 'percent of total billed charges' "
    "and negotiated_percentage is null and coalesce(nullif(gross, 0), nullif(cash, 0)) > 15 * negotiated_dollar) or "
    "(code_type in ('MS-DRG', 'APR-DRG') and negotiated_dollar <= 100) or "
    "(gross > 0 and negotiated_dollar >= 10000 and negotiated_dollar > 100 * gross) or "
    "(code_type <> 'HCPCS' and gross >= 10 and negotiated_dollar >= 2000 and negotiated_dollar > 100 * gross) or "
    "(code_type = 'CPT' and negotiated_dollar >= 1000000), false)"
)
# A median_amount of 999999999 (or any run of nines) is "no data", not an amount (Evanston: 163,934 cells).
SENTINEL_AMOUNT = ("(median_amount >= 99999999 and median_amount = round(median_amount) and "
                   "regexp_full_match(cast(cast(median_amount as bigint) as varchar), '9+'))")
# Also reject $0.01 placeholder medians (Baystate), <= $100 DRG medians, and >100x-gross whole-encounter medians on CPTs.
IMPLAUSIBLE_MEDIAN = (
    f"coalesce(({SENTINEL_AMOUNT}) or "
    "(median_amount <= 0.05 and (code_type <> 'HCPCS' or coalesce(nullif(gross, 0), nullif(cash, 0)) > 20)) or "
    "(code_type <> 'HCPCS' and median_amount < 1 and coalesce(nullif(gross, 0), nullif(cash, 0)) > 20) or "
    "(code_type in ('MS-DRG', 'APR-DRG') and median_amount <= 100) or "
    "(code_type <> 'HCPCS' and gross >= 10 and median_amount >= 2000 and median_amount > 100 * gross) or "
    "(code_type = 'CPT' and median_amount >= 1000000), false)"
)
# A CPT code can cover several things a hospital prices separately (one side or both, with or without contrast,
# complete or limited, screening or diagnostic, 2D or 3D). Each cue below reads one of those from a line's own
# description. A dimension only splits a hospital's price levels where its lines disagree on it (at least two
# distinct values, see VARIANT_SQL); the code's published roll-up always pools every line.
_D = "lower(description)"
VARIANT_DIMS = {
    "contrast": f"""case when not regexp_matches({_D}, 'contrast|\\bcontr\\b|\\bcon\\b|\\bdye\\b') then null
        when regexp_matches({_D}, 'with.*without|without.*with|w/o.*(w/[^o]|\\bwith\\b)|(w/[^o]|\\bwith\\b).*w/o|w/wo|w\\+wo|\\bwwo\\b|\\bwo\\b.*\\bw\\b|\\bw\\b.*\\bwo\\b') then 'with and without contrast'
        when regexp_matches({_D}, 'w/o|\\bwo\\b|without|\\bnon-?con|no contrast') then 'without contrast'
        when regexp_matches({_D}, '\\bw/\\s*(contrast|con\\b|iv|dye)|\\bwith\\b|\\bw\\s+(contrast|con\\b|iv)') then 'with contrast' end""",
    "side": f"""case when regexp_matches({_D}, '\\bbilat|\\bbil\\b|\\bbi-lat') and not regexp_matches({_D}, '\\buni-?lat|\\bunil\\b') then 'both sides'
        when regexp_matches({_D}, '\\buni-?lat|\\bunil\\b') and not regexp_matches({_D}, '\\bbilat|\\bbil\\b|\\bbi-lat') then 'one side' end""",
    "extent": f"""case when regexp_matches({_D}, '\\bcomplete\\b|\\bcmplt\\b|\\bcompl\\b') and not regexp_matches({_D}, '\\blimited\\b|\\bltd\\b|\\blim\\b') then 'complete'
        when regexp_matches({_D}, '\\blimited\\b|\\bltd\\b|\\blim\\b') and not regexp_matches({_D}, '\\bcomplete\\b|\\bcmplt\\b|\\bcompl\\b') then 'limited' end""",
    "purpose": f"""case when regexp_matches({_D}, '\\bscreen|\\bscrn\\b') and not regexp_matches({_D}, '\\bdiag|\\bdx\\b') then 'screening'
        when regexp_matches({_D}, '\\bdiag|\\bdx\\b') and not regexp_matches({_D}, '\\bscreen|\\bscrn\\b') then 'diagnostic' end""",
    "tech": f"""case when regexp_matches({_D}, '\\b3d\\b|tomo') then '3D' end""",
}
# Variants are for visit and imaging codes: not the 80000-89999 laboratory range, where one code covers many different
# tests (an immunoassay, a probe) that no keyword separates, and not supplies or drugs (sizes, strengths).
# Only well-formed codes: hospital files contain junk like "G0/16" in code columns. (Shared with `pipeline qa`.)
WELL_FORMED_CODE = ("case code_type when 'CPT' then regexp_full_match(code, '[0-9]{4}[0-9A-Z]') "
                    "when 'HCPCS' then regexp_full_match(code, '[A-Z][0-9]{4}') "
                    "when 'MS-DRG' then regexp_full_match(code, '[0-9]{3}') "
                    "when 'APR-DRG' then regexp_full_match(code, '[0-9]{3}(-[1-4])?') end")
# Blank or literal "NULL"/"NA"/"N/A" modifiers count as unmodified (KU Health uses "NULL", Straith uses "NA"). Shared with qa.py.
UNMODIFIED_SQL = "(modifiers is null or upper(trim(modifiers)) in ('', 'NULL', 'NA', 'N/A'))"
# The dollar a row prices at: its negotiated dollar amount, else the median the file reports (percent-of-charges rates).
RATE_SQL = (f"case when negotiated_dollar > 0 and not {IMPLAUSIBLE_DOLLAR} then negotiated_dollar "
            f"when (negotiated_dollar is null or {IMPLAUSIBLE_DOLLAR}) and median_amount > 0 and not {IMPLAUSIBLE_MEDIAN} then median_amount end")
VARIANT_CODE_OK = "regexp_matches(code, '^[0-9]') and not regexp_matches(code, '^8[0-9]{4}')"
# Hospitals whose cash column just repeats the list price (cash == list on 95%+ of at least 30 rows). Set in run():
# that is a field filled in, not a cash price, so it is published as no cash price (list price only).
CASH_SAME_AS_LIST: set[str] = set()
# Hospitals whose cash column just repeats the list price: shown as list price only (part of what a slice contains).
CASH_SAME_SQL = """
        select ccn from (select ccn, count(*) as n, avg((abs(gross - cash) < 0.005)::int) as same
                         from code_hosp where gross > 0 and cash > 0 and cash_src is null and variant = '' group by ccn)
        where n >= 30 and same >= 0.95"""
HOSP_FP: dict[str, str] = {}   # ccn -> fingerprint of what its code_hosp rows were built from (set by run)
# Every code any hospital prices is published, CPT and APR-DRG included. Code titles for those two
# sets are still only ours (catalog labels); otherwise a code is shown by number plus each
# hospital's own wording for it. See docs/data-licensing.md.

# Explode codes, normalize code types and codes, attach hospital, payer and source. `distinct` drops
# byte-identical duplicate rows hospitals repeat; the sort (code, then payer/plan) puts similar rows
# together again, which is what keeps the Parquet near its pre-dedupe size (unsorted it was 2.7x).
RATES_SQL = """
copy (
  select * from (
  with exploded as (
    select * exclude (x), upper(trim(x.code)) as raw_code,
           regexp_replace(upper(coalesce(x.type, '')), '[\\s_]', '', 'g') as raw_type
    from (select c.* exclude (codes, src_row),
                 -- The chargemaster line behind a row: its non-billing codes (CDM, LOCAL, CASE-..., NDC, ...) and its revenue
                 -- code. A hospital can list one CPT on several lines at different prices (docs/data-quality.md, DQ-21).
                 array_to_string(list_transform(list_filter(c.codes, lambda y: regexp_replace(upper(coalesce(y.type, '')), '[\\s_]', '', 'g')
                     not in ('MS-DRG', 'MSDRG', 'DRG', 'MS-DRGS', 'APR-DRG', 'APRDRG', 'CPT', 'HCPCS', 'CPT4', 'HCPCS/CPT', 'CPT/HCPCS',
                             'RC', 'REV', 'REVENUE', 'REVENUECODE')), lambda y: y.type || ':' || y.code), '|') as line_codes,
                 list_filter(c.codes, lambda y: regexp_replace(upper(coalesce(y.type, '')), '[\\s_]', '', 'g')
                     in ('RC', 'REV', 'REVENUE', 'REVENUECODE'))[1].code as revenue_code,
                 unnest(c.codes) as x from '{src}' c)
  ),
  typed as (
    select *,
      case
        when raw_type in ('MS-DRG', 'MSDRG', 'DRG', 'MS-DRGS') then 'MS-DRG'
        when raw_type in ('APR-DRG', 'APRDRG') then 'APR-DRG'
        when raw_type in ('CPT', 'HCPCS', 'CPT4', 'HCPCS/CPT', 'CPT/HCPCS') then
          case when regexp_full_match(left(raw_code, 5), '[A-Z][0-9]{{4}}') then 'HCPCS'
               when regexp_full_match(left(raw_code, 5), '[0-9]{{4}}[0-9FTU]') then 'CPT'
               else raw_type end
        else raw_type
      end as code_type
    from exploded
  )
  select distinct f.ccn, t.file_id, t.code_type,
         case when t.code_type = 'MS-DRG' then
                case when regexp_full_match(t.raw_code, '^\\D*[0-9]{{1,3}}\\D*$')
                     then lpad(regexp_extract(t.raw_code, '([0-9]{{1,3}})', 1), 3, '0')
                     else t.raw_code end
              -- APR-DRG prices differ several-fold by severity (SOI 1-4): keep it, as "NNN-S".
              when t.code_type = 'APR-DRG' then
                lpad(regexp_extract(t.raw_code, '^\\D*([0-9]{{1,3}})', 1), 3, '0')
                || coalesce('-' || nullif(regexp_extract(t.raw_code, '^\\D*[0-9]{{1,3}}\\D+([1-4])\\D*$', 1), ''),
                            '-' || nullif(regexp_extract(t.raw_code, '^([0-9]{{3}})([1-4])$', 2), ''), '')
              when t.code_type in ('CPT', 'HCPCS') then left(t.raw_code, 5)
              else t.raw_code end as code,
         t.description, t.setting, t.billing_class, t.modifiers, t.drug_unit, t.drug_unit_type,
         t.gross, t.cash, t.min, t.max,
         t.payer_name, t.plan_name, p.insurer, p.product,
         t.negotiated_dollar, t.negotiated_percentage, t.negotiated_algorithm, t.methodology,
         t.median_amount, t.p10_amount, t.p90_amount, t.allowed_count, t.notes, nullif(t.line_codes, '') as line_codes, t.revenue_code,
         f.last_updated_on as source_date, f.mrf_url as source_url
  from typed t
  join files f using (file_id)
  left join payers p on p.payer_name = t.payer_name and p.plan_name is not distinct from t.plan_name
  where t.raw_code <> ''
) order by code_type, code, payer_name, plan_name
) to '{dest}' (format parquet, compression zstd, compression_level 9, row_group_size 1000000)
"""


def iso_date(value: str | None) -> str | None:
    """Hospitals write last_updated_on as 2026-03-31, 3/31/2026 or 03/31/26; return YYYY-MM-DD."""
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%Y/%m/%d", "%m-%d-%Y"):
        try:
            return datetime.datetime.strptime((value or "").strip(), fmt).date().isoformat()
        except ValueError:
            continue
    return None


def load_payer_rules() -> tuple[list[tuple[str, re.Pattern]], list[tuple[str, re.Pattern]]]:
    cfg = yaml.safe_load((paths.CONFIG / "payers.yaml").read_text())
    compile_ = lambda rules: [(r["name"], re.compile(r["pattern"], re.I)) for r in rules]
    return compile_(cfg["insurers"]), compile_(cfg["products"])


def classify_payer(payer: str | None, plan: str | None, insurers, products) -> tuple[str, str]:
    text = f"{payer or ''} | {plan or ''}"
    insurer = next((name for name, pat in insurers if pat.search(text)), "Other")
    product = next((name for name, pat in products if pat.search(text)), "commercial")
    return insurer, product


def staged_regions() -> list[Path]:
    """Every staged/{id}/ region, from any config/metros/*.yaml already ingested."""
    return sorted(p for p in paths.STAGED.iterdir() if p.is_dir() and not p.name.startswith("_"))


def load_files(con) -> None:
    """file_id -> hospital(s) and source info, unioned across regions and deduped by CCN."""
    idx = con.execute(f"""
        select mrf_url, ccn, max(last_updated_on) as last_updated_on, max(source_page_url) as source_page_url
        from read_parquet('{paths.STAGED}/*/mrf_index.parquet') where http_status = 200 group by all""").fetchall()
    con.execute("create table files (file_id varchar, ccn varchar, mrf_url varchar, last_updated_on varchar, source_page_url varchar)")
    con.executemany("insert into files values (?, ?, ?, ?, ?)", [(file_id(u), c, u, iso_date(d), s) for u, c, d, s in idx])


def rates_version() -> str:
    """What the rates files are built with: change the SQL, the date parsing or the payer rules and they are all rebuilt."""
    return hashlib.sha1((RATES_SQL + inspect.getsource(iso_date) + (paths.CONFIG / "payers.yaml").read_text()).encode()).hexdigest()


def charge_identity(charges: Path) -> list:
    """What a charges file is, from its meta (the server's validators, the parser version and the row count), the same on any
    machine: a cache keyed on this survives being restored from the bucket, where file modified times do not."""
    meta_file = charges.with_name(charges.stem + ".meta.json")
    meta = json.loads(meta_file.read_text()) if meta_file.exists() else {}
    return [meta.get(k) for k in ("etag", "last_modified", "content_length", "parser_version", "rows", "payload_bytes", "last_updated_on")]


def _stage_rate_on_disk(con, cf: Path, tmp: Path, sql: str) -> None:
    """Fallback for huge (100M+ row) single-hospital charge files: run RATES_SQL in an isolated disk-backed DuckDB
    connection with higher memory limit and smaller Parquet row groups so sort+distinct+zstd cannot OOM."""
    tmp_dir = paths.ensure(paths.DATA / "tmp")
    db_path = tmp_dir / f"_stage_rate_{cf.stem}.duckdb"
    for p in (db_path, db_path.with_suffix(".duckdb.wal")):
        p.unlink(missing_ok=True)
    files_rows = con.execute("select file_id, ccn, mrf_url, last_updated_on, source_page_url from files where file_id = ?",
                             [cf.stem]).fetchall()
    payer_rows = con.execute("select payer_name, plan_name, insurer, product from payers").fetchall()
    dcon = duckdb.connect(str(db_path), config={"memory_limit": resources.gb(max(resources.BUILD_SHARE, 0.50)),
                                                "temp_directory": str(tmp_dir)})
    try:
        dcon.execute("set threads = 1")
        dcon.execute("set preserve_insertion_order = false")
        dcon.execute("create table files (file_id varchar, ccn varchar, mrf_url varchar, last_updated_on varchar, source_page_url varchar)")
        if files_rows:
            dcon.executemany("insert into files values (?, ?, ?, ?, ?)", files_rows)
        dcon.execute("create table payers (payer_name varchar, plan_name varchar, insurer varchar, product varchar)")
        if payer_rows:
            dcon.executemany("insert into payers values (?, ?, ?, ?)", payer_rows)
        # 250k row groups keep the zstd-9 writer buffer 4x smaller than 1M while remaining fast to scan.
        disk_sql = sql.replace("row_group_size 1000000", "row_group_size 250000")
        dcon.execute(disk_sql.format(src=cf, dest=tmp))
    finally:
        dcon.close()
        for p in (db_path, db_path.with_suffix(".duckdb.wal")):
            p.unlink(missing_ok=True)


def stage_rates(con, regions: list[Path], only: set[str] | None = None) -> tuple[int, int]:
    """Row-level dataset, one Parquet per source file (staged/{region}/rates/), rebuilt from the region's charges
    where they changed. Needs the `files` table. Also used by `pipeline qa` after an ingest with no build.
    `only`: build just these files (ids), the ones whose hospitals changed; None for all. Returns (files rebuilt, regions with
    charges)."""
    glob = ",".join(f"'{p}'" for r in regions for p in sorted((r / "charges").glob("*.parquet")) if only is None or p.stem in only) or "''"
    # Payer normalization on distinct names only (~1.5k pairs, not 50M rows).
    insurers, products = load_payer_rules()
    pairs = [] if glob == "''" else con.execute(f"select distinct payer_name, plan_name from read_parquet([{glob}], union_by_name = true) "
                                              "where payer_name is not null").fetchall()
    con.execute("create or replace table payers (payer_name varchar, plan_name varchar, insurer varchar, product varchar)")
    if pairs:   # duckdb's executemany rejects an empty list (nothing changed since the last build)
        con.executemany("insert into payers values (?, ?, ?, ?)",
                        [(p, q, *classify_payer(p, q, insurers, products)) for p, q in pairs])

    # Only files whose charges (or the payer rules) changed are rebuilt. Written per region (that's where
    # `ingest` put the charges), deduped by file_id by the caller since two regions can share a file.
    version = rates_version()
    con.execute("set threads = 4")  # per-file sort + zstd 9 is CPU-bound and bounded in memory
    rebuilt, n_regions = 0, 0
    for region in regions:
        rates_dir = paths.ensure(region / "rates")
        version_file = rates_dir / "_version"
        if not version_file.exists() or version_file.read_text() != version:
            for old in rates_dir.glob("*.parquet"):
                old.unlink()
            version_file.write_text(version)
        charge_files = sorted((region / "charges").glob("*.parquet"))
        if not charge_files:
            continue
        n_regions += 1
        live = {f.stem for f in charge_files}
        for stale in rates_dir.glob("*.parquet"):
            if stale.stem not in live:
                stale.unlink()
        for cf in charge_files:
            if only is not None and cf.stem not in only:
                continue
            dest = rates_dir / cf.name
            if dest.exists() and dest.stat().st_size > 0 and dest.stat().st_mtime > cf.stat().st_mtime:
                # Up to date, unless an earlier run left it empty while the charges have rows (a file replaced mid-run).
                if not (pq.read_metadata(dest).num_rows == 0 < pq.read_metadata(cf).num_rows):
                    continue
            sql = RATES_SQL
            if "src_row" not in {r[0] for r in con.execute(f"describe select * from '{cf}'").fetchall()}:
                sql = sql.replace("exclude (codes, src_row)", "exclude (codes)")  # charges ingested before src_row existed
            n_rows = pq.read_metadata(cf).num_rows
            threads = 1 if (cf.stat().st_size > 80e6 or n_rows > 15_000_000) else 2
            con.execute(f"set threads = {threads}")
            tmp = dest.with_suffix(".parquet.tmp")  # written whole, then renamed: a killed run never leaves a half file
            try:
                if n_rows > 50_000_000:
                    _stage_rate_on_disk(con, cf, tmp, sql)
                else:
                    con.execute(sql.format(src=cf, dest=tmp))
            except duckdb.OutOfMemoryException:
                tmp.unlink(missing_ok=True)
                if threads > 1:
                    con.execute("set threads = 1")
                    try:
                        con.execute(sql.format(src=cf, dest=tmp))
                    except duckdb.OutOfMemoryException:
                        tmp.unlink(missing_ok=True)
                        _stage_rate_on_disk(con, cf, tmp, sql)
                else:
                    _stage_rate_on_disk(con, cf, tmp, sql)
            tmp.replace(dest)
            rebuilt += 1
    con.execute("set threads = 1")
    return rebuilt, n_regions


_T0 = [0.0, 0.0]


def lap(what: str) -> None:
    """Print how long the step just finished took (and the build so far), to see where the time goes."""
    now = time.time()
    _T0[0] = _T0[0] or now
    print(f"  [{what}: {now - (_T0[1] or _T0[0]):,.0f}s, build so far {now - _T0[0]:,.0f}s]", flush=True)
    _T0[1] = now


def run() -> None:
    _T0[:] = [time.time(), time.time()]
    regions = staged_regions()
    if not regions:
        raise SystemExit("no staged/{region} data found; run hospitals/discover/ingest first")
    out = paths.ensure(paths.OUT / "data")
    tmp_dir = paths.ensure(paths.DATA / "tmp")
    build_db = tmp_dir / "build_main.duckdb"
    for p in (build_db, Path(str(build_db) + ".wal")):
        p.unlink(missing_ok=True)
    # Disk-backed main DB so 50-state code_hosp (~3,500 hospitals) spills cleanly on a 16 GB laptop.
    con = duckdb.connect(str(build_db), config={"memory_limit": resources.gb(max(resources.BUILD_SHARE, 0.45)),
                                                "temp_directory": str(tmp_dir)})
    try:
        _run(con, regions, out)
    finally:
        con.close()
        for p in (build_db, Path(str(build_db) + ".wal")):
            p.unlink(missing_ok=True)


def _run(con, regions: list[Path], out: Path) -> None:
    con.execute("set enable_progress_bar = false")
    con.execute("set preserve_insertion_order = false")  # lets large COPYs stream
    # A single thread means one hash-aggregate state instead of one per thread: on this machine's
    # 17GB, the map()/list() aggregates in code_hosp OOM'd even at 12GB with 4 threads.
    con.execute("set threads = 1")

    # One hospital directory, deduped by CCN: the same hospital can be staged under more than
    # one region config (e.g. Rush University is in both `chicago` and `illinois`).
    con.execute(f"""
        create table hospitals as
        select * exclude (filename) from (
          select * from read_parquet('{paths.STAGED}/*/hospitals.parquet', filename = true)
          where ccn not in ({",".join(repr(c) for c in closed_ccns()) or "''"})
          qualify row_number() over (partition by ccn order by filename) = 1
        )""")
    con.execute("create table ccn_zip3 as select ccn, left(zip, 3) as zip3 from hospitals")

    load_files(con)
    # Which hospitals need aggregating again is decided from what their charges files are (portable), before any rates exist:
    # the rates are derived, and only built, below, for the hospitals that changed.
    file_ccns: dict[str, set[str]] = {}
    for fid, ccn in con.execute("select file_id, ccn from files").fetchall():
        file_ccns.setdefault(fid, set()).add(ccn)
    # One charges file per file_id nationwide: a file ingested under two regions is byte-identical in both.
    charge_files: dict[str, Path] = {}
    for region in regions:
        for p in sorted((region / "charges").glob("*.parquet")):
            charge_files.setdefault(p.stem, p)
    ccn_charges: dict[str, list[str]] = {}
    for fid, path in charge_files.items():
        for ccn in file_ccns.get(fid, set()):
            ccn_charges.setdefault(ccn, []).append(f"{fid}:{charge_identity(path)}")
    rv = rates_version()
    medicare_file = paths.NATIONAL / "medicare_inpatient.parquet"
    medicare_id = hashlib.sha1(medicare_file.read_bytes()).hexdigest() if medicare_file.exists() else ""
    # --- per code, per hospital -------------------------------------------------------
    # Only priced public codes; modifiers are kept out of the headline (a modifier changes the service).
    medicare_file = paths.NATIONAL / "medicare_inpatient.parquet"
    if medicare_file.exists():
        con.execute(f"create view medicare as select * from '{medicare_file}'")
    else:
        con.execute("create table medicare (ccn varchar, drg varchar, description varchar, discharges int, "
                    "avg_charge double, avg_total_payment double, avg_medicare_payment double, data_year varchar)")
    quality_file = paths.NATIONAL / "quality.parquet"
    if quality_file.exists():
        con.execute(f"create view quality as select * from '{quality_file}'")
    else:
        con.execute("create table quality (ccn varchar, hcahps_star int, psi90_score double, "
                    "psi90_compare varchar, hipknee_score double, hipknee_compare varchar)")
    # National Medicare average per DRG, discharge-weighted: context where a hospital has none.
    con.execute("""create table medicare_national as
        select drg, round(sum(avg_total_payment * discharges) / sum(discharges), 2) as avg,
               sum(discharges)::int as n, any_value(data_year) as year
        from medicare group by drg""")

    # A negotiated dollar amount counts toward the headline only when it is a price for the whole
    # service: per-diem rates are per day, so they are counted but kept out of the statistics.
    code_hosp_query = f"""
        with r as (
          select *, coalesce(setting, 'both') as setting_,
                 coalesce(rate, 0) > 0 and coalesce(methodology, '') <> 'per diem'
                   and not regexp_matches(coalesce(payer_name, '') || ' ' || coalesce(plan_name, ''), '{NON_CONTRACTED_RE}') as priced,
                 coalesce(rate, 0) > 0 and coalesce(methodology, '') <> 'per diem'
                   and regexp_matches(coalesce(payer_name, '') || ' ' || coalesce(plan_name, ''), '{NON_CONTRACTED_RE}')
                   and not regexp_matches(coalesce(payer_name, ''), '{SELF_PAY_RE}') as non_contracted,
                 coalesce(rate, 0) > 0 and coalesce(methodology, '') <> 'per diem'
                   and regexp_matches(coalesce(payer_name, ''), '{SELF_PAY_RE}') as self_pay,
                 -- Whose bill this is: the hospital's (facility) or a doctor's (professional). Files that don't say
                 -- ('both' or blank) are 'any'. Never averaged together: a doctor's fee is a fraction of a hospital's.
                 case billing_class when 'facility' then 'facility' when 'professional' then 'professional' else 'any' end as billing
          from (
            select *, least(rate, coalesce(nullif(p10_amount, 0), rate)) as lo,
                      greatest(rate, coalesce(nullif(p90_amount, 0), rate)) as hi
            from (
            -- Rates quoted as a percent of charges or an algorithm have no fixed dollar amount, but
            -- hospitals must also publish the median of what the insurer actually paid (median_amount).
            -- Where both exist they agree (ratio 1.0), so use it when there is no dollar amount.
            -- Only the columns the statistics need: carrying notes, URLs and the other text fields
            -- through this (materialized) CTE made the temp spill exceed 40 GB.
            select ccn, code_type, code, setting, billing_class, modifiers, gross, cash, min, max, payer_name, plan_name,
                   insurer, product, negotiated_dollar, methodology, source_date, description,
                   {RATE_SQL} as rate, {IMPLAUSIBLE_DOLLAR} as impl,
                   p10_amount, p90_amount, __DIMS__
            from read_parquet(__FILES__)
            )
          )
          where code_type in {PUBLIC_CODE_TYPES} and {UNMODIFIED_SQL}
            and ccn in (__CCNS__)
            -- Only well-formed codes: hospital files contain junk like "G0/16" in code columns.
            and {WELL_FORMED_CODE}
        ),
        -- A dimension splits a hospital's price levels only where its own lines disagree on it. `variant` is '' for the
        -- roll-up (every line pooled, always published); the second pass keeps just the lines with a label.
        vg as (
          select ccn, code_type, code, setting_, billing, __VCOUNTS__ from r where code_type = 'CPT' and {VARIANT_CODE_OK} group by all
        ),
        rv as (
          select * from (select r.*, __VARIANT__ as variant from r __VJOIN__) __VWHERE__
        ),
        base as (
          select code_type, code, ccn, setting_ as setting, billing, variant,
                 median(gross) filter (gross > 0) as gross,
                 median(cash) filter (cash > 0) as cash,
                 median(rate) filter (self_pay) as self_pay_rate,
                 min(min) filter (min > 0) as min_rate,
                 max(max) filter (max > 0) as max_rate,
                 count(*) filter (priced) as n_rates,
                 count(*) filter (priced and (negotiated_dollar is null or impl)) as n_estimated,
                 count(*) filter (negotiated_dollar > 0 and methodology = 'per diem') as n_per_diem,
                 min(rate) filter (priced) as neg_min,
                 quantile_cont(rate, 0.25) filter (priced) as neg_p25,
                 median(rate) filter (priced) as neg_median,
                 quantile_cont(rate, 0.10) filter (priced) as neg_p10,
                 quantile_cont(rate, 0.90) filter (priced) as neg_p90,
                 min(gross) filter (gross > 0) as gross_lo,
                 max(gross) filter (gross > 0) as gross_hi,
                 count(distinct round(gross, 2)) filter (gross > 0) as gross_levels,
                 quantile_cont(rate, 0.75) filter (priced) as neg_p75,
                 max(rate) filter (priced) as neg_max,
                 median(lo) filter (priced) as neg_lo,
                 median(hi) filter (priced) as neg_hi,
                 max(source_date) as source_date
          from rv group by all
        ),
        -- The hospital's own wording for this code: its most common, and on a tie the alphabetically first, so a rebuild
        -- gives the same text (mode() and any_value() pick whichever row a thread meets first).
        lab as (
          select ccn, code_type, code, setting_ as setting, billing, variant, description as hospital_label from (
            select ccn, code_type, code, setting_, billing, variant, description, count(*) as n from rv group by all)
          qualify row_number() over (partition by ccn, code_type, code, setting_, billing, variant order by n desc, description) = 1
        ),
        by_insurer as (
          select code_type, code, ccn, setting, billing, variant,
                 map_from_entries(list({{'key': insurer || '|' || product, 'value': round(med, 2)}})) as insurers,
                 map_from_entries(list({{'key': insurer || '|' || product, 'value': [round(med_lo, 2), round(med_hi, 2)]}})) as insurer_range
          from (select code_type, code, ccn, setting_ as setting, billing, variant, insurer, product, median(rate) as med,
                       median(lo) as med_lo, median(hi) as med_hi
                from rv where priced and insurer is not null group by all)
          group by all
        ),
        by_product as (
          select code_type, code, ccn, setting, billing, variant,
                 map_from_entries(list({{'key': product, 'value': round(med, 2)}})) as products,
                 map_from_entries(list({{'key': product, 'value': [round(med_lo, 2), round(med_hi, 2)]}})) as product_range
          from (select code_type, code, ccn, setting_ as setting, billing, variant, product, median(rate) as med,
                       median(lo) as med_lo, median(hi) as med_hi
                from rv where priced and product is not null group by all)
          group by all
        ),
        by_non_contracted as (
          select code_type, code, ccn, setting, billing, variant,
                 map_from_entries(list({{'key': insurer, 'value': round(med, 2)}})) as non_contracted
          from (select code_type, code, ccn, setting_ as setting, billing, variant, insurer, median(rate) as med
                from rv where non_contracted and insurer is not null group by all)
          group by all
        )
        select b.* replace (coalesce(b.cash, b.self_pay_rate) as cash),
               case when b.cash is null and b.self_pay_rate is not null then 'self_pay' end as cash_src,
               lab.hospital_label, p.products, p.product_range, i.insurers, i.insurer_range, nc.non_contracted,
               m.avg_total_payment as medicare_avg, m.discharges as medicare_n, m.data_year as medicare_year
        from base b
        left join lab using (code_type, code, ccn, setting, billing, variant)
        left join by_product p using (code_type, code, ccn, setting, billing, variant)
        left join by_insurer i using (code_type, code, ccn, setting, billing, variant)
        left join by_non_contracted nc using (code_type, code, ccn, setting, billing, variant)
        left join medicare m on b.code_type = 'MS-DRG' and m.drg = b.code and m.ccn = b.ccn
        where b.gross is not null or b.cash is not null or b.self_pay_rate is not null or b.n_rates > 0"""

    # The aggregation sorts and groups hundreds of millions of rows, spilling tens of GB of temp
    # files when run in one go. Every result row is keyed by hospital, so building a few hospitals
    # at a time gives identical output while spilling only a fraction as much.
    # 0.4 GB of rates per batch needed about 12 GB; the memory limit is a share of RAM now, so the batches shrink with it.
    batch_cap = 0.4e9 * min(1.0, resources.RAM * resources.BUILD_SHARE / 12e9)
    # A hospital's rows depend only on its own charges files, the query, the variant rules, the payer rules and the Medicare table,
    # so each hospital's result is kept (staged/_build/code_hosp/{ccn}.parquet) under a fingerprint of those inputs, made of what
    # the charges files are (not where or when they were written). A build re-aggregates only the hospitals whose files changed: a
    # monthly refresh touches a fraction of them, and adding a state touches only its own.
    cache_dir = paths.ensure(paths.STAGED / "_build" / "code_hosp")
    query_version = hashlib.sha1((code_hosp_query + repr(VARIANT_DIMS) + medicare_id + rv).encode()).hexdigest()[:16]

    def fingerprint(ccn: str) -> str:
        return hashlib.sha1((query_version + "|" + "|".join(sorted(ccn_charges.get(ccn, [])))).encode()).hexdigest()

    all_ccns = set(ccn_charges)
    HOSP_FP.clear()
    HOSP_FP.update({ccn: fingerprint(ccn) for ccn in all_ccns})

    stale = []
    for ccn in sorted(all_ccns):
        key_file, data_file = cache_dir / f"{ccn}.key", cache_dir / f"{ccn}.parquet"
        if not (data_file.exists() and key_file.exists() and key_file.read_text() == fingerprint(ccn)):
            stale.append(ccn)
    for old in cache_dir.glob("*.parquet"):   # a hospital no longer in the build
        if old.stem not in all_ccns:
            old.unlink()
            (cache_dir / f"{old.stem}.key").unlink(missing_ok=True)
    print(f"code_hosp: {len(all_ccns) - len(stale)} hospitals unchanged since the last build, {len(stale)} to aggregate", flush=True)

    # The rates are derived from the charges and only needed for the hospitals being aggregated: build just those.
    stale_set = set(stale)
    stale_fids = {fid for fid in charge_files if file_ccns.get(fid, set()) & stale_set}
    rebuilt, n_regions = stage_rates(con, regions, only=stale_fids)
    lap('rates')
    rate_files: dict[str, Path] = {}
    for region in regions:
        for fid in stale_fids:
            if (region / "rates" / f"{fid}.parquet").exists():
                rate_files.setdefault(fid, region / "rates" / f"{fid}.parquet")
    ccn_bytes: dict[str, float] = {}
    for fid, path in rate_files.items():
        linked = file_ccns.get(fid, set())
        for ccn in linked & stale_set:
            ccn_bytes[ccn] = ccn_bytes.get(ccn, 0) + path.stat().st_size / len(linked)
    print(f"rates: built {rebuilt} files across {n_regions} regions; {len(rate_files):,} files for {len(stale)} hospitals to aggregate, "
          f"{sum(p.stat().st_size for p in rate_files.values()) / 1e6:,.0f} MB", flush=True)

    batches: list[list[str]] = []
    batch_bytes: list[float] = []
    for ccn in sorted(stale, key=lambda c: -ccn_bytes.get(c, 0)):
        nbytes = ccn_bytes.get(ccn, 0)
        for i, used in enumerate(batch_bytes):
            if used + nbytes <= batch_cap and len(batches[i]) < 40:
                batches[i].append(ccn); batch_bytes[i] += nbytes
                break
        else:
            batches.append([ccn]); batch_bytes.append(nbytes)
    batch_db = paths.ensure(paths.DATA / "tmp") / "code_hosp_batch.duckdb"
    for n, ccns in enumerate(batches, 1):
        wanted = set(ccns)
        files_sql = "[" + ",".join(f"'{path}'" for fid, path in rate_files.items() if file_ccns.get(fid, set()) & wanted) + "]"
        ccn_list = ",".join(f"'{c}'" for c in ccns)
        base_query = (code_hosp_query.replace("__FILES__", files_sql).replace("__CCNS__", ccn_list)
                      .replace("__DIMS__", ", ".join(f"{e} as {k}_" for k, e in VARIANT_DIMS.items()))
                      .replace("__VCOUNTS__", ", ".join(f"count(distinct {k}_) as n_{k}" for k in VARIANT_DIMS)))
        label = ("nullif(concat_ws(' · ', " + ", ".join(f"case when vg.n_{k} >= 2 then r.{k}_ end" for k in VARIANT_DIMS) + "), '')")

        def run_batch(chunks: int) -> None:
            # Each batch runs in a fresh, disk-backed connection so large hospitals spill cleanly and RAM resets every batch.
            # When a single hospital's rates exceed 300 MB (e.g. 133M-row UT/AZ files), partitioning by hash(code) % chunks
            # keeps every (ccn, code_type, code) intact (bit-for-bit identical medians/variants) while cutting peak RAM by chunks x.
            batch_db.unlink(missing_ok=True)
            Path(str(batch_db) + ".wal").unlink(missing_ok=True)
            bcon = duckdb.connect(str(batch_db), config={"memory_limit": resources.gb(max(resources.BUILD_SHARE, 0.50)),
                                                         "temp_directory": str(paths.ensure(paths.DATA / "tmp"))})
            try:
                bcon.execute("set enable_progress_bar = false")
                bcon.execute("set preserve_insertion_order = false")
                bcon.execute("set threads = 1")
                if medicare_file.exists():
                    bcon.execute(f"create view medicare as select * from '{medicare_file}'")
                else:
                    bcon.execute("create table medicare (ccn varchar, drg varchar, description varchar, discharges int, "
                                 "avg_charge double, avg_total_payment double, avg_medicare_payment double, data_year varchar)")
                needle = f"and ccn in ({ccn_list})"
                for k in range(chunks):
                    q = base_query if chunks == 1 else base_query.replace(needle, f"{needle} and (hash(code) % {chunks} = {k})")
                    rollup = q.replace("__VARIANT__", "''").replace("__VJOIN__", "").replace("__VWHERE__", "")
                    variants = (q.replace("__VARIANT__", label).replace("__VWHERE__", "where variant is not null")
                                .replace("__VJOIN__", "join vg using (ccn, code_type, code, setting_, billing)"))
                    if k == 0:
                        bcon.execute("create table code_hosp_batch as " + rollup)
                    else:
                        bcon.execute("insert into code_hosp_batch " + rollup)
                    bcon.execute("insert into code_hosp_batch " + variants)
                for ccn in ccns:
                    tmp = cache_dir / f"{ccn}.parquet.tmp"
                    bcon.execute(f"copy (select * from code_hosp_batch where ccn = '{ccn}') to '{tmp}' (format parquet, compression zstd)")
                    tmp.replace(cache_dir / f"{ccn}.parquet")   # data first, then the key that vouches for it
                    (cache_dir / f"{ccn}.key").write_text(fingerprint(ccn))
            finally:
                bcon.close()
                batch_db.unlink(missing_ok=True)
                Path(str(batch_db) + ".wal").unlink(missing_ok=True)

        initial_chunks = 8 if batch_bytes[n - 1] > 300e6 else 1
        for chunks in ([initial_chunks, 16] if initial_chunks > 1 else [1, 8, 16]):
            try:
                run_batch(chunks)
                break
            except duckdb.OutOfMemoryException:
                if chunks == 16:
                    raise
        print(f"code_hosp: batch {n}/{len(batches)} ({len(ccns)} hospitals)", flush=True)
    cached = ",".join(f"'{cache_dir / f'{ccn}.parquet'}'" for ccn in sorted(all_ccns))
    con.execute(f"create table code_hosp as select * from read_parquet([{cached}], union_by_name = true)")
    lap('code_hosp')
    # Code labels. CPT descriptions (and APR-DRG titles) are copyrighted by the AMA (and 3M), so for
    # those we show only our own catalog label; MS-DRG titles and HCPCS Level II descriptions are
    # CMS's and public domain. See docs/data-licensing.md.
    labels = catalog_labels()
    auto = {k: v for k, v in auto_labels().items() if k not in labels}  # reviewed catalog labels win
    con.execute("create table our_labels (code_type varchar, code varchar, label varchar, src varchar)")
    con.executemany("insert into our_labels values (?, ?, ?, ?)",
                    [(t, c, l, "ours") for (t, c), l in labels.items()] + [(t, c, l, "auto") for (t, c), l in auto.items()])
    con.execute("""
        create table code_desc as
        with used as (select code_type, code, count(distinct ccn) as hospitals from code_hosp group by all),
        -- the most common wording; a tie goes to the alphabetically first, so a rebuild gives the same text
        hosp_text as (
          select code_type, code, hospital_label as text from (
            select code_type, code, hospital_label, count(*) as n
            from code_hosp
            where code_type in ('MS-DRG', 'HCPCS') and variant = '' and hospital_label is not null group by all)
          qualify row_number() over (partition by code_type, code order by n desc, hospital_label) = 1
        ),
        cms_drg as (select drg as code, max(description) as text from medicare group by 1)
        select u.code_type, u.code,
               coalesce(o.label,
                        case when u.code_type = 'MS-DRG' then coalesce(d.text, h.text)
                             when u.code_type = 'HCPCS' then h.text end) as description,
               case when o.label is not null then o.src
                    when u.code_type = 'MS-DRG' and d.text is not null then 'cms'
                    when u.code_type in ('MS-DRG', 'HCPCS') and h.text is not null then 'hospitals' end as description_source,
               u.hospitals
        from used u
        left join our_labels o using (code_type, code)
        left join hosp_text h using (code_type, code)
        left join cms_drg d on u.code_type = 'MS-DRG' and d.code = u.code""")

    for name in ("hospitals.json", "index.json", "codes.json", "zips.json", "zip3.json", "meta.json", "code", "service"):
        p = out / name
        if p.is_dir():
            shutil.rmtree(p)
        elif p.exists():
            p.unlink()
    CASH_SAME_AS_LIST.clear()
    CASH_SAME_AS_LIST.update(ccn for (ccn,) in con.execute(CASH_SAME_SQL).fetchall())
    print(f"cash price equals list price on nearly every row at {len(CASH_SAME_AS_LIST)} hospitals: shown as list price only", flush=True)
    lap('code labels')
    write_hospitals(con, out)
    packer = pack.Packer(paths.OUT)
    # Service slices are staged on disk: each ZIP3's core pack is assembled from them plus the
    # MS-DRG/APR-DRG codes while the code stream is read below.
    svc_dir = paths.STAGED / "_build" / "svc"   # kept between builds: a ZIP3 whose hospitals did not change keeps its slices
    n_services, service_metas, zip3_keys = write_services(con, out, svc_dir)
    lap('services')
    n_codes = write_codes(con, out, packer, svc_dir, zip3_keys)
    lap('codes')
    for sid, doc in service_metas.items():
        pack.add_on_locations(doc, packer)
        packer.add_meta(f"svc/{sid}", doc)
    manifest = packer.finish()
    lap('packs')
    write_zips(con, out)
    write_meta(con, out)
    lap('zips and meta')
    parts = sum(len(v) for k, v in manifest["packs"].items() if k != "meta" for v in v.values())
    size = sum(p.stat().st_size for p in (paths.OUT / "pack").rglob("*") if p.is_file())
    print(f"published: {n_codes:,} code slices, {n_services} services -> {parts:,} part files + "
          f"{len(manifest['packs']['meta'])} metadata files ({size / 1e6:,.1f} MB, incl. last build's) in {paths.OUT}")


def _src_hash(*objs) -> str:
    """A fingerprint of these functions' source: a cache keyed on it is dropped when any of them is edited."""
    return hashlib.sha1("".join(inspect.getsource(o) for o in objs).encode()).hexdigest()


def _round(v, nd=2):
    return None if v is None else round(v, nd)


def _price(r: dict) -> dict:
    """Compact price record for JSON."""
    p = {"ccn": r["ccn"], "setting": r["setting"]}
    if r.get("billing") in ("facility", "professional"):
        p["billing"] = r["billing"]
    if r.get("variant"):
        p["variant"] = r["variant"]  # one of the services this code covers at this hospital (see VARIANT_DIMS)
    if r.get("hospital_label"):
        p["hospital_label"] = r["hospital_label"]
    for k in ("gross", "cash", "min_rate", "max_rate", "neg_min", "neg_p25", "neg_median", "neg_p75", "neg_max"):
        if k == "cash" and r["ccn"] in CASH_SAME_AS_LIST:
            continue  # the hospital's "cash price" column just repeats its list price
        if r.get(k) is not None:
            p[k] = _round(r[k])
    if r.get("cash_src") and r.get("cash") is not None and r["ccn"] not in CASH_SAME_AS_LIST:
        p["cash_src"] = r["cash_src"]  # taken from the hospital's "Self Pay" line
    for k in ("n_rates", "n_per_diem", "n_estimated"):
        if r.get(k):
            p[k] = r[k]
    if r.get("products"):
        p["products"] = dict(sorted(r["products"].items()))
    if r.get("insurers"):
        p["insurers"] = dict(sorted(r["insurers"].items()))
    # Best/worst case: median across plans of each plan's 10th/90th percentile paid. Only kept where a
    # hospital actually reports a spread; elsewhere the UI shows the typical figure for all three.
    for key, mids, rng in (("insurer_range", r.get("insurers"), r.get("insurer_range")),
                           ("product_range", r.get("products"), r.get("product_range"))):
        spread = {k: [round(lo, 2), round(hi, 2)] for k, (lo, hi) in (rng or {}).items()
                  if (mid := (mids or {}).get(k)) and (lo < mid * 0.995 or hi > mid * 1.005)}
        if spread:
            p[key] = dict(sorted(spread.items()))
    # Pooled over every line and plan the hospital lists for this code: the 10th-90th percentile of what insurers
    # pay, and the spread of list prices where the code is listed at several different prices (several lines).
    if r.get("neg_p10") is not None and r.get("n_rates", 0) > 1 and r["neg_p90"] > r["neg_p10"] * 1.005:
        p["neg_p10"], p["neg_p90"] = _round(r["neg_p10"]), _round(r["neg_p90"])
    if (r.get("gross_levels") or 0) > 1 and r["gross_hi"] > 1.25 * r["gross_lo"]:
        p["gross_lo"], p["gross_hi"], p["gross_levels"] = _round(r["gross_lo"]), _round(r["gross_hi"]), r["gross_levels"]
    if r.get("neg_lo") is not None and r.get("neg_median") and (
            r["neg_lo"] < r["neg_median"] * 0.995 or r["neg_hi"] > r["neg_median"] * 1.005):
        p["neg_lo"], p["neg_hi"] = _round(r["neg_lo"]), _round(r["neg_hi"])
    if r.get("non_contracted"):
        p["non_contracted"] = dict(sorted(r["non_contracted"].items()))
    if r.get("medicare_avg"):
        p["medicare"] = {"avg_paid": _round(r["medicare_avg"]), "patients": r["medicare_n"], "year": r["medicare_year"]}
    if r.get("source_date"):
        p["source_date"] = r["source_date"]
    return p


def _dump(path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, separators=(",", ":"), ensure_ascii=False))


def write_hospitals(con, out) -> None:
    rows = con.execute("""
        select h.ccn, h.name, h.address, h.city, h.state, h.zip, h.county, h.hospital_type, h.lat, h.lon,
               h.cms_star_rating, q.hcahps_star, q.psi90_score, q.psi90_compare, q.hipknee_score, q.hipknee_compare,
               list(distinct f.mrf_url) filter (f.mrf_url is not null) as price_files,
               max(f.last_updated_on) as source_date,
               (select count(*) > 0 from code_hosp c where c.ccn = h.ccn and c.n_rates > 0) as has_insurer_rates
        from hospitals h
        left join files f using (ccn)
        left join quality q using (ccn)
        group by all order by h.name""").fetchall()
    cols = ["ccn", "name", "address", "city", "state", "zip", "county", "type", "lat", "lon",
            "cms_star_rating", "hcahps_star", "psi90_score", "psi90_compare", "hipknee_score", "hipknee_compare",
            "price_files", "source_date", "has_insurer_rates"]
    hospitals = [dict(zip(cols, r)) for r in rows]
    sites.attach(hospitals)
    # Hospitals that list a cash price for many outpatient procedures usually price them at a steady share of
    # what insurers pay, so that share can stand in where they list no cash price for one procedure (the app
    # does this for outpatient bills only and says so). [median cash / typical insurer rate, how many
    # procedures it rests on, share of them within 10% of that median]; only where at least 60 procedures
    # agree at least half the time (held-out: median error 3%, 88% within 25%).
    ratios = {ccn: [round(med, 3), n, round(agree, 2)] for ccn, med, n, agree in con.execute("""
        with r as (
            select ccn, cash / typ as ratio from (
                select ccn, cash, coalesce(element_at(products, 'commercial')[1], neg_median) as typ
                from code_hosp
                where variant = '' and code_type in ('CPT', 'HCPCS') and setting in ('outpatient', 'both') and cash > 0 and billing <> 'professional'
                  and cash_src is null)
            where typ > 0),
        m as (select ccn, median(ratio) as med, count(*) as n from r group by ccn having count(*) >= 60)
        select m.ccn, any_value(m.med), any_value(m.n), avg((abs(r.ratio / m.med - 1) <= 0.10)::int)
        from r join m using (ccn) group by m.ccn""").fetchall() if agree >= 0.5 and ccn not in CASH_SAME_AS_LIST}
    for h in hospitals:
        if h["ccn"] in ratios:
            h["cash_ratio"] = ratios[h["ccn"]]
        if h["ccn"] in CASH_SAME_AS_LIST:
            h["cash_is_list"] = True
    _dump(out / "hospitals.json", hospitals)
    con.execute("create or replace table hospitals_out (ccn varchar, type varchar, lat double, lon double, source_date varchar)")
    con.executemany("insert into hospitals_out values (?, ?, ?, ?, ?)", [(r[0], r[7], r[8], r[9], r[17]) for r in rows])


def write_codes(con, out, packer, svc_dir, zip3_keys) -> int:
    """Pack each ZIP3's code slices (and its services', from svc_dir). A ZIP3 whose key (its hospitals' price rows, the
    catalog and this code) is unchanged is taken from the cache: its part files are already in pack/ and only where each
    slice sits is needed, to rebuild the metadata. Returns the number of code slices."""
    catalog = set(catalog_labels())
    version = _src_hash(write_codes, _price, _round, pack.dumps, pack.Packer.add_zip3) + str(pack.PART_BYTES) + hashlib.sha1(
        repr(sorted(catalog)).encode()).hexdigest()
    keys = {z: hashlib.sha1((version + "|" + k).encode()).hexdigest() for z, k in zip3_keys.items()}
    cache_dir = paths.ensure(paths.STAGED / "_build" / "zip3")
    for old in cache_dir.glob("*.json"):
        if old.stem not in keys:
            old.unlink()
    cached: dict[str, dict] = {}
    for z, key in keys.items():
        f = cache_dir / f"{z}.json"
        if f.exists():
            d = json.loads(f.read_text())
            if d["key"] == key and all((packer.pack / kind / f"{z}-{i}-{h}.bin").exists()
                                       for kind, hashes in d["packs"].items() for i, h in enumerate(hashes)):
                cached[z] = d
    for z, d in cached.items():
        packer.add_cached_zip3(z, d["packs"], d["locs"])
    stale = sorted(z for z in keys if z not in cached)
    print(f"codes: {len(cached)} ZIP3s unchanged since the last build, {len(stale)} to pack", flush=True)
    descs = {(t, c): (d, src, n)
             for t, c, d, src, n in con.execute("select * from code_desc").fetchall()}
    # [type, code, label or null, hospitals]: codes without a label are found by number.
    _dump(out / "codes.json", sorted([[t, c, d, n] for (t, c), (d, _, n) in descs.items()]))
    national = {drg: {"avg_paid": avg, "patients": n, "year": year}
                for drg, avg, n, year in con.execute("select * from medicare_national").fetchall()}
    rbcs = rbcs_categories()
    meta_docs = {}
    for (t, c), (d, src, _) in descs.items():
        doc = {"type": t, "code": c, "description": d, "description_source": src}
        if t in ("CPT", "HCPCS") and c in rbcs:
            doc["category"] = rbcs[c]
        if t == "MS-DRG" and c in national:
            doc["medicare_national"] = national[c]
        doc["site_kinds"] = sites.code_kinds(t, c)
        meta_docs[pack.meta_key(t, c)] = doc
    # Stream the (large) result, grouped by ZIP3 then code: one ZIP3's slices are in memory at a time
    # (a dense metro is a few hundred MB). No other query may run on `con` until it is consumed.
    cur = con.execute("""
        select h.*, z.zip3 from code_hosp h
        join ccn_zip3 z on z.ccn = h.ccn
        where list_contains(?::varchar[], z.zip3)
        order by z.zip3, h.code_type, h.code, h.ccn, h.setting, h.billing, h.variant""", [stale])   # every key: a tie sorts differently run to run
    cols = [d[0] for d in cur.description]
    n, key, group, zip3, slices = 0, None, [], None, {k: [] for k in pack.KINDS}
    done = set(cached)
    n += sum(d["n"] for d in cached.values())

    def end_zip3():
        code_slices = sum(len(items) for items in slices.values())
        for f in sorted((svc_dir / zip3).glob("[!_]*.json")) if (svc_dir / zip3).is_dir() else []:
            slices["core"].append((f"svc/{f.stem}", f.read_bytes()))
        for kind, items in slices.items():
            packer.add_zip3(kind, zip3, items)
        mine = packer.by_zip3.get(zip3, {"packs": {}, "locs": {}})
        (cache_dir / f"{zip3}.json").write_text(json.dumps({"key": keys[zip3], "n": code_slices, "packs": mine["packs"], "locs": mine["locs"]}))
        done.add(zip3)

    def flush():
        slices[pack.kind_of(key[1])].append((pack.meta_key(key[1], key[2]), pack.dumps({"hospitals": group})))

    while batch := cur.fetchmany(50_000):
        for row in batch:
            r = dict(zip(cols, row))
            # CPT/APR-DRG wording in hospital files is usually the AMA's/3M's own text: for codes
            # outside our catalog we publish the number, prices and our own title, never that text.
            if r["code_type"] in ("CPT", "APR-DRG") and (r["code_type"], r["code"]) not in catalog:
                r["hospital_label"] = None
            k = (r["zip3"], r["code_type"], r["code"])
            if k != key:
                if key is not None:
                    flush()
                    n += 1
                    group = []
                if r["zip3"] != zip3:
                    if zip3 is not None:
                        end_zip3()
                        slices = {k_: [] for k_ in pack.KINDS}
                    zip3 = r["zip3"]
            key = k
            group.append(_price(r))
    if key is not None:
        flush()
        n += 1
        end_zip3()
    # ZIP3s with a service but no code rows at all.
    for d in sorted(p for p in svc_dir.glob("*") if p.is_dir() and p.name not in done):
        zip3, slices = d.name, {k_: [] for k_ in pack.KINDS}
        end_zip3()
    # Metadata last: it records where each code's slices ended up.
    for mk, doc in meta_docs.items():
        packer.add_meta(mk, doc)
    return n


def rbcs_categories() -> dict[str, str]:
    """CMS's Restructured BETOS Classification System (config/rbcs.csv, from data.cms.gov): a
    government-written type of service for each billing code, e.g. "Imaging > CT Scan > CT/CTA - Head
    and Neck". Not a description of the code, so it carries no AMA wording."""
    out = {}
    with open(paths.CONFIG / "rbcs.csv", newline="") as f:
        for row in csv.DictReader(f):
            out[row["code"]] = " > ".join(x for x in (row["category"], row["subcategory"], row["family"]) if x)
    return out


def auto_labels() -> dict[tuple[str, str], str]:
    """Plain-language CPT titles written for codes outside the service catalog
    (config/code_labels/*.yaml, `CPT: {"70486": "..."}`). Not human-reviewed: the site says so."""
    out = {}
    for f in sorted((paths.CONFIG / "code_labels").glob("*.yaml")):
        for code_type, by_code in (yaml.safe_load(f.read_text()) or {}).items():
            for code, label in by_code.items():
                out[(code_type, str(code))] = str(label).strip()
    return out


def catalog_labels() -> dict[tuple[str, str], str]:
    """Our own plain-language label for every code in the service catalog."""
    catalog = yaml.safe_load((paths.CONFIG / "services.yaml").read_text())["services"]
    labels = {}
    for svc in catalog:
        for comp in svc["components"]:
            for c in [comp["primary"], *comp.get("alternates", [])]:
                if c.get("label"):
                    labels[(c["type"], c["code"])] = c["label"]
                    if c["type"] == "APR-DRG" and "-" not in c["code"]:
                        labels.setdefault((c["type"], f"{c['code']}-1"), c["label"] + ", minor severity")
    return labels


def cash_comparison(pairs, min_n=8):
    """How often a plan's price beats the hospital's cash price, for one service: per plan, the number of
    hospitals, the % where the plan's rate is below cash, and the median rate/cash. `pairs` is
    (cash, typical insurer rate, {insurer|product: rate}) per hospital. Plans with fewer than min_n
    hospitals are left out (too few to say anything about)."""
    def stat(vals):
        if len(vals) < min_n:
            return None
        ratios = sorted(rate / cash for rate, cash in vals)
        return [len(vals), round(100 * sum(1 for rate, cash in vals if rate < cash * 0.99) / len(vals)), round(ratios[len(ratios) // 2], 2)]
    out = {}
    if s := stat([(t, c) for c, t, _ in pairs if c and t]):
        out["typical"] = s
    for k in sorted({k for _, _, ins in pairs for k in ins if not k.startswith("Other|")}):
        if s := stat([(ins[k], c) for c, _, ins in pairs if c and k in ins]):
            out[k] = s
    return out


def billing_rule(facility_codes: set, comp: dict) -> tuple[tuple[str, ...], str | None]:
    """Which rows may price this bill, and which kind is preferred. A component can say `billing: any` to take
    them all. Otherwise a hospital bill takes facility rows and unlabeled ones, never professional. A doctor's fee
    takes professional rows first; any other row for its code is allowed only if that code is a hospital bill nowhere
    in the catalog: for knee, hip and prostate surgery the same CPT is the outpatient hospital fee (in the sibling
    service), so only a professional row can be the doctor's fee there. (Elsewhere hospitals label doctor-type codes
    "facility" all the time: births lose 38% of their doctor's fees if those are dropped.)"""
    if comp.get("billing") == "any":
        return ("facility", "professional", "any"), ("professional" if comp["role"] == "professional" else None)
    if comp["role"] != "professional":
        return ("facility", "any"), "facility"
    codes = {(c["type"], c["code"]) for c in [comp["primary"], *comp.get("alternates", [])]}
    return (("professional",) if codes & facility_codes else ("professional", "any", "facility")), "professional"


def write_services(con, out, svc_dir) -> tuple[int, dict[str, dict], dict[str, str]]:
    """Per ZIP3, each service's slice (svc_dir/{zip3}/{service}.json) and the figures the service index needs from that
    ZIP3 (_pairs.json). A ZIP3 is redone only when one of its hospitals' price rows, the service catalog or this code changed
    (its `_key`); the rest is read back. Returns the services, their metadata and each ZIP3's key (write_codes builds on it)."""
    catalog = yaml.safe_load((paths.CONFIG / "services.yaml").read_text())["services"]
    hospital_type = dict(con.execute("select ccn, type from hospitals_out").fetchall())
    # Codes that are some service's hospital bill: their professional rows are the doctor's fee, nothing else is.
    facility_codes = {(c["type"], c["code"]) for sv in catalog for co in sv["components"] if co["role"] != "professional"
                      for c in [co["primary"], *co.get("alternates", [])]}
    zip3_ccns: dict[str, list[str]] = {}
    for ccn, z in con.execute("select ccn, zip3 from ccn_zip3").fetchall():
        zip3_ccns.setdefault(z, []).append(ccn)
    version = _src_hash(write_services, billing_rule, _price, _round, pack.dumps) + hashlib.sha1(CASH_SAME_SQL.encode()).hexdigest() + hashlib.sha1(
        (paths.CONFIG / "services.yaml").read_bytes()).hexdigest()
    keys = {z: hashlib.sha1((version + "|" + "|".join(f"{c}:{HOSP_FP.get(c, '-')}:{hospital_type.get(c)}" for c in sorted(cs))).encode()).hexdigest()
            for z, cs in zip3_ccns.items()}
    svc_dir.mkdir(parents=True, exist_ok=True)
    for d in svc_dir.iterdir():   # a ZIP3 that no longer has hospitals
        if d.is_dir() and d.name not in keys:
            shutil.rmtree(d)
    stale = []
    for z, key in sorted(keys.items()):
        key_file = svc_dir / z / "_key"
        if not (key_file.exists() and key_file.read_text() == key):
            shutil.rmtree(svc_dir / z, ignore_errors=True)
            (svc_dir / z).mkdir(parents=True)
            stale.append(z)
    print(f"services: {len(keys) - len(stale)} ZIP3s unchanged since the last build, {len(stale)} to build", flush=True)
    zp: dict[str, dict] = {z: {} for z in stale}   # zip3 -> service id -> {"n": hospitals, "pairs": [...]}
    service_metas = {}
    for svc in catalog:
        comp_meta = []  # role/setting/codes only, shared by every ZIP3 shard
        by_zip3: dict[str, list[list[dict]]] = {}  # zip3 -> [hospitals per component, in order]
        for i, comp in enumerate(svc["components"]):
            codes = [comp["primary"], *comp.get("alternates", [])]
            comp_meta.append({"role": comp["role"], "setting": comp["setting"], "codes": codes})
            if not stale:
                continue
            order = {}
            for j, c in enumerate(codes):
                order.setdefault((c["type"], c["code"]), j)
                if c["type"] == "APR-DRG" and "-" not in c["code"]:
                    order.setdefault((c["type"], f"{c['code']}-1"), j)  # lowest severity
            allowed, preferred = billing_rule(facility_codes, comp)
            # A hospital bill takes the hospital's (facility, or unlabeled) rows for its setting; a doctor's fee
            # takes professional rows in any setting. Never both kinds in one price: they differ several-fold.
            setting_sql = "and h.setting in (?, 'both')" if comp["role"] != "professional" else "and ? is not null"
            rows = con.execute(f"""
                select h.*, z.zip3 from code_hosp h
                semi join (select unnest(?::varchar[]) as code_type, unnest(?::varchar[]) as code) w using (code_type, code)
                join ccn_zip3 z on z.ccn = h.ccn
                where h.variant = '' and h.billing in ({", ".join(repr(b) for b in allowed)}) {setting_sql}
                  and list_contains(?::varchar[], z.zip3)
                order by h.ccn, h.code_type, h.code, h.setting, h.billing""",
                [[t for t, _ in order], [c for _, c in order], comp["setting"], stale]).fetchall()
            cols = [d[0] for d in con.description]
            # Per hospital: the headline uses the most preferred code the hospital publishes.
            best: dict[str, dict] = {}
            for row in rows:
                r = dict(zip(cols, row))
                # Most preferred code first; for the same code, a row for exactly this setting beats a row that
                # says it applies to "both" (the file lists a charge under either setting, but a setting-specific
                # row is the better statement of this bill).
                rank = (order[(r["code_type"], r["code"])],
                        0 if r["billing"] == preferred or preferred is None else 1 if r["billing"] == "any" else 2,
                        0 if r["setting"] == comp["setting"] else 1)
                if r["ccn"] not in best or rank < best[r["ccn"]]["_rank"]:
                    best[r["ccn"]] = r | {"_rank": rank}
            excluded = set(svc.get("exclude_hospital_types") or [])
            for r in best.values():
                if hospital_type.get(r["ccn"]) in excluded:
                    continue
                mine = zp[r["zip3"]].setdefault(svc["id"], {"n": 0, "pairs": []})
                if i == 0:
                    mine["pairs"].append([None if r["ccn"] in CASH_SAME_AS_LIST else r.get("cash"),
                                          (r.get("products") or {}).get("commercial") or r.get("neg_median"),
                                          dict(r.get("insurers") or {})])
                mine["n"] += 1
                bucket = by_zip3.setdefault(r["zip3"], [[] for _ in svc["components"]])
                bucket[i].append(_price(r) | {"code_type": r["code_type"], "code": r["code"]})
        meta = {k: svc.get(k) for k in ("id", "name", "category", "notes", "not_included", "reviewed")}
        # Optional extras a person can add to the total (epidural, newborn care, ...): just the
        # name and code, the client loads that code's own ZIP3 shards when one is ticked.
        add_ons = [{"id": a["id"], "name": a["name"], "codes": [a["primary"]], "setting": a.get("setting"), "billing": a.get("billing")} for a in svc.get("add_ons") or []]
        service_metas[svc["id"]] = (meta | {"components": comp_meta, "site_kinds": sites.service_kinds(svc)}
                                    | ({"add_ons": add_ons} if add_ons else {}))
        for zip3, per_comp in by_zip3.items():
            for hs in per_comp:
                hs.sort(key=lambda h: h["ccn"])
            (svc_dir / zip3 / f"{svc['id']}.json").write_bytes(
                pack.dumps({"components": [{"hospitals": hs} for hs in per_comp]}))
    for z in stale:   # the key last: a ZIP3 without it is redone
        (svc_dir / z / "_pairs.json").write_bytes(pack.dumps(zp[z]))
        (svc_dir / z / "_key").write_text(keys[z])
    # The index: per service, how many hospitals and how its plans compare with cash, over every ZIP3.
    figures: dict[str, dict] = {}   # service id -> {"n", "pairs"}
    for z in keys:
        for sid, f in json.loads((svc_dir / z / "_pairs.json").read_text()).items():
            total = figures.setdefault(sid, {"n": 0, "pairs": []})
            total["n"] += f["n"]
            total["pairs"] += f["pairs"]
    index = []
    for svc in catalog:
        f = figures.get(svc["id"], {"n": 0, "pairs": []})
        # "TYPE:code" for every code the service covers, so the search box can send someone who
        # types a billing code to the plain-language service that rolls it up.
        codes = [f"{c['type']}:{c['code']}" for comp in svc["components"]
                 for c in [comp["primary"], *comp.get("alternates", [])]]
        index.append({k: svc.get(k) for k in ("id", "name", "synonyms", "category", "reviewed")}
                     | {"hospitals": f["n"], "codes": codes, "cash_cmp": cash_comparison([tuple(p) for p in f["pairs"]])})
    _dump(out / "index.json", {"services": index})
    return len(catalog), service_metas, keys


def write_zips(con, out) -> None:
    """Every US ZIP code center (Census ZCTA gazetteer), for 'distance from ZIP', plus a ZIP3
    (3-digit prefix) centroid table the frontend uses to decide which nearby service/code
    shards to fetch for the hospitals currently in view."""
    cached = fetch_zcta_gazetteer()
    rows = con.execute(f"""
        select trim(GEOID), round(INTPTLAT, 4), round(trim(INTPTLONG)::double, 4)
        from read_csv('{cached}', delim = '\t', header = true, types = {{'GEOID': 'VARCHAR'}})""").fetchall()
    _dump(out / "zips.json", {z: [lat, lon] for z, lat, lon in rows})
    zip3 = con.execute(f"""
        select left(trim(GEOID), 3), round(avg(INTPTLAT), 3), round(avg(trim(INTPTLONG)::double), 3)
        from read_csv('{cached}', delim = '\t', header = true, types = {{'GEOID': 'VARCHAR'}})
        group by 1""").fetchall()
    _dump(out / "zip3.json", {z: [lat, lon] for z, lat, lon in zip3})


def write_meta(con, out) -> None:
    s, n, w, e, newest, oldest = con.execute(
        "select min(lat), max(lat), min(lon), max(lon), max(source_date), min(source_date) from hospitals_out"
    ).fetchone()
    # Every insurer|product pair any hospital lists, so the plan list can be complete before anything is searched.
    plan_keys = [k for (k,) in con.execute(
        "select distinct k from (select unnest(map_keys(insurers)) as k from code_hosp where insurers is not null) order by k").fetchall()]
    product_keys = [k for (k,) in con.execute(
        "select distinct k from (select unnest(map_keys(products)) as k from code_hosp where products is not null) order by k").fetchall()]
    _dump(out / "meta.json", {
        "plans": {"insurers": plan_keys, "products": product_keys},
        "id": "usa", "name": "United States", "bounds": [[s, w], [n, e]],
        "data_dates": {"oldest": oldest, "newest": newest},
        "built": datetime.date.today().isoformat(),
    })
