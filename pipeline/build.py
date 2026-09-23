"""Step 4: normalize, aggregate and publish static files.

Inputs: staged/{metro}/charges/*.parquet, mrf_index.parquet, hospitals.parquet,
config/payers.yaml, config/services.yaml.

Outputs:
  staged/{metro}/rates/{file_id}.parquet cleaned row-level dataset (the open download)
  out/{metro}/hospitals.json            map pins and source info
  out/{metro}/index.json                services + synonyms (small; loaded first)
  out/{metro}/codes.json                every code with a price: [type, code, description, hospitals]
  out/{metro}/code/{TYPE}/{code}.json   prices for one code at each hospital
  out/{metro}/service/{id}.json         prices for one service at each hospital
  out/{metro}/zips.json                 ZIP code centers in the area (Census), for "distance from ZIP"
  out/{metro}/meta.json                 area name, map bounds, data dates

Every price in the output is a published number (or a median/min/max of published
numbers). Nothing is estimated. Medicare benchmarks are what Medicare actually paid
(CMS Medicare Inpatient Hospitals by Provider and Service), where CMS reports them.
"""

import datetime
import hashlib
import inspect
import json
import re
import shutil

import duckdb
import yaml

from . import paths
from .ingest import file_id
from .metro import Metro

PUBLIC_CODE_TYPES = ("CPT", "HCPCS", "MS-DRG", "APR-DRG")
# Code sets owned by the AMA (CPT) and 3M (APR-DRG): the site publishes only codes in our
# service catalog, under our own labels. Everything else stays in the staged data, ready to
# publish if we get a license. See docs/data-licensing.md.
CATALOG_ONLY_TYPES = ("CPT", "APR-DRG")

# Explode codes, normalize code types and codes, attach hospital, payer and source.
RATES_SQL = """
copy (
  with exploded as (
    select * exclude (x), upper(trim(x.code)) as raw_code,
           regexp_replace(upper(coalesce(x.type, '')), '[\\s_]', '', 'g') as raw_type
    from (select c.* exclude (codes), unnest(c.codes) as x from '{src}' c)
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
  select f.ccn, t.file_id, t.code_type,
         case when t.code_type = 'MS-DRG' then lpad(regexp_extract(t.raw_code, '([0-9]{{1,3}})', 1), 3, '0')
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
         t.median_amount, t.p10_amount, t.p90_amount, t.allowed_count, t.notes,
         f.last_updated_on as source_date, f.mrf_url as source_url
  from typed t
  join files f using (file_id)
  left join payers p on p.payer_name = t.payer_name and p.plan_name is not distinct from t.plan_name
  where t.raw_code <> ''
) to '{dest}' (format parquet, compression zstd)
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


def run(metro: Metro) -> None:
    staged = paths.STAGED / metro.id
    out = paths.OUT / metro.id
    con = duckdb.connect(config={"memory_limit": "8GB", "temp_directory": str(paths.ensure(paths.DATA / "tmp"))})
    con.execute("set enable_progress_bar = false")
    con.execute("set preserve_insertion_order = false")  # lets large COPYs stream

    # file_id -> hospital(s) and source info.
    idx = con.execute(f"""
        select mrf_url, ccn, any_value(last_updated_on) as last_updated_on, any_value(source_page_url) as source_page_url
        from '{staged / 'mrf_index.parquet'}' where http_status = 200 group by all""").fetchall()
    con.execute("create table files (file_id varchar, ccn varchar, mrf_url varchar, last_updated_on varchar, source_page_url varchar)")
    con.executemany("insert into files values (?, ?, ?, ?, ?)", [(file_id(u), c, u, iso_date(d), s) for u, c, d, s in idx])
    con.execute(f"create view charges as select * from read_parquet('{staged / 'charges'}/*.parquet')")

    # Payer normalization on distinct names only (~1.5k pairs, not 50M rows).
    insurers, products = load_payer_rules()
    pairs = con.execute("select distinct payer_name, plan_name from charges where payer_name is not null").fetchall()
    con.execute("create table payers (payer_name varchar, plan_name varchar, insurer varchar, product varchar)")
    con.executemany("insert into payers values (?, ?, ?, ?)",
                    [(p, q, *classify_payer(p, q, insurers, products)) for p, q in pairs])

    # Row-level dataset, one Parquet per source file: bounded memory, and only files whose
    # charges (or the payer rules) changed are rebuilt.
    rates_dir = paths.ensure(staged / "rates")
    # Rebuild everything when the SQL or payer rules change; otherwise only changed charge files.
    version = hashlib.sha1((RATES_SQL + inspect.getsource(iso_date)
                            + (paths.CONFIG / "payers.yaml").read_text()).encode()).hexdigest()
    version_file = rates_dir / "_version"
    if not version_file.exists() or version_file.read_text() != version:
        for old in rates_dir.glob("*.parquet"):
            old.unlink()
        version_file.write_text(version)
    charge_files = sorted((staged / "charges").glob("*.parquet"))
    live = {f.stem for f in charge_files}
    for stale in rates_dir.glob("*.parquet"):
        if stale.stem not in live:
            stale.unlink()
    rebuilt = 0
    for cf in charge_files:
        dest = rates_dir / cf.name
        if dest.exists() and dest.stat().st_mtime > cf.stat().st_mtime:
            continue
        con.execute(RATES_SQL.format(src=cf, dest=dest))
        rebuilt += 1
    rates = f"{rates_dir}/*.parquet"
    n_rates = con.execute(f"select count(*) from '{rates}'").fetchone()[0]
    size = sum(p.stat().st_size for p in rates_dir.glob("*.parquet"))
    print(f"rates: rebuilt {rebuilt} of {len(charge_files)} files; {n_rates:,} rows, {size / 1e6:,.0f} MB -> {rates_dir}")

    # --- per code, per hospital -------------------------------------------------------
    # Only priced public codes; modifiers are kept out of the headline (a modifier changes the service).
    medicare_file = paths.NATIONAL / "medicare_inpatient.parquet"
    if medicare_file.exists():
        con.execute(f"create view medicare as select * from '{medicare_file}'")
    else:
        con.execute("create table medicare (ccn varchar, drg varchar, description varchar, discharges int, "
                    "avg_charge double, avg_total_payment double, avg_medicare_payment double, data_year varchar)")
    # National Medicare average per DRG, discharge-weighted: context where a hospital has none.
    con.execute("""create table medicare_national as
        select drg, round(sum(avg_total_payment * discharges) / sum(discharges), 2) as avg,
               sum(discharges)::int as n, any_value(data_year) as year
        from medicare group by drg""")

    # A negotiated dollar amount counts toward the headline only when it is a price for the whole
    # service: per-diem rates are per day, so they are counted but kept out of the statistics.
    con.execute(f"""
        create table code_hosp as
        with r as (
          select *, coalesce(setting, 'both') as setting_,
                 negotiated_dollar > 0 and coalesce(methodology, '') <> 'per diem' as priced
          from '{rates}'
          where code_type in {PUBLIC_CODE_TYPES} and (modifiers is null or modifiers = '')
            -- Only well-formed codes: hospital files contain junk like "G0/16" in code columns.
            and case code_type when 'CPT' then regexp_full_match(code, '[0-9]{{4}}[0-9A-Z]')
                               when 'HCPCS' then regexp_full_match(code, '[A-Z][0-9]{{4}}')
                               when 'MS-DRG' then regexp_full_match(code, '[0-9]{{3}}')
                               when 'APR-DRG' then regexp_full_match(code, '[0-9]{{3}}(-[1-4])?') end
        ),
        base as (
          select code_type, code, ccn, setting_ as setting,
                 median(gross) filter (gross > 0) as gross,
                 median(cash) filter (cash > 0) as cash,
                 min(min) filter (min > 0) as min_rate,
                 max(max) filter (max > 0) as max_rate,
                 count(*) filter (priced) as n_rates,
                 count(*) filter (negotiated_dollar > 0 and methodology = 'per diem') as n_per_diem,
                 min(negotiated_dollar) filter (priced) as neg_min,
                 quantile_cont(negotiated_dollar, 0.25) filter (priced) as neg_p25,
                 median(negotiated_dollar) filter (priced) as neg_median,
                 quantile_cont(negotiated_dollar, 0.75) filter (priced) as neg_p75,
                 max(negotiated_dollar) filter (priced) as neg_max,
                 any_value(source_date) as source_date,
                 mode(description) as hospital_label  -- the hospital's own wording for this code
          from r group by all
        ),
        by_insurer as (
          select code_type, code, ccn, setting,
                 map_from_entries(list({{'key': insurer || '|' || product, 'value': round(med, 2)}})) as insurers
          from (select code_type, code, ccn, setting_ as setting, insurer, product, median(negotiated_dollar) as med
                from r where priced and insurer is not null group by all)
          group by all
        ),
        by_product as (
          select code_type, code, ccn, setting,
                 map_from_entries(list({{'key': product, 'value': round(med, 2)}})) as products
          from (select code_type, code, ccn, setting_ as setting, product, median(negotiated_dollar) as med
                from r where priced and product is not null group by all)
          group by all
        )
        select b.*, p.products, i.insurers,
               m.avg_total_payment as medicare_avg, m.discharges as medicare_n, m.data_year as medicare_year
        from base b
        left join by_product p using (code_type, code, ccn, setting)
        left join by_insurer i using (code_type, code, ccn, setting)
        left join medicare m on b.code_type = 'MS-DRG' and m.drg = b.code and m.ccn = b.ccn
        where b.gross is not null or b.cash is not null or b.n_rates > 0""")
    # Code labels. CPT descriptions (and APR-DRG titles) are copyrighted by the AMA (and 3M), so for
    # those we show only our own catalog label; MS-DRG titles and HCPCS Level II descriptions are
    # CMS's and public domain. See docs/data-licensing.md.
    labels = catalog_labels()
    con.execute("create table our_labels (code_type varchar, code varchar, label varchar)")
    con.executemany("insert into our_labels values (?, ?, ?)", [(t, c, l) for (t, c), l in labels.items()])
    con.execute(f"""
        create table code_desc as
        with used as (select code_type, code, count(distinct ccn) as hospitals from code_hosp group by all),
        hosp_text as (
          select r.code_type, r.code, mode(r.description) as text
          from '{rates}' r semi join used using (code_type, code)
          where r.code_type in ('MS-DRG', 'HCPCS') group by all
        ),
        cms_drg as (select drg as code, any_value(description) as text from medicare group by 1)
        select u.code_type, u.code,
               coalesce(o.label,
                        case when u.code_type = 'MS-DRG' then coalesce(d.text, h.text)
                             when u.code_type = 'HCPCS' then h.text end) as description,
               case when o.label is not null then 'ours'
                    when u.code_type = 'MS-DRG' and d.text is not null then 'cms'
                    when u.code_type in ('MS-DRG', 'HCPCS') and h.text is not null then 'hospitals' end as description_source,
               u.hospitals
        from used u
        left join our_labels o using (code_type, code)
        left join hosp_text h using (code_type, code)
        left join cms_drg d on u.code_type = 'MS-DRG' and d.code = u.code""")

    if out.exists():
        shutil.rmtree(out)
    paths.ensure(out)
    write_hospitals(con, staged, out)
    n_codes = write_codes(con, out)
    n_services = write_services(con, out)
    write_zips(con, out)
    write_meta(con, metro, out)
    write_metro_index()
    print(f"published: {n_codes:,} code files, {n_services} service files -> {out}")
    size = sum(p.stat().st_size for p in out.rglob("*.json"))
    print(f"static output: {size / 1e6:,.1f} MB across {sum(1 for _ in out.rglob('*.json')):,} files")


def _round(v, nd=2):
    return None if v is None else round(v, nd)


def _price(r: dict) -> dict:
    """Compact price record for JSON."""
    p = {"ccn": r["ccn"], "setting": r["setting"]}
    if r.get("hospital_label"):
        p["hospital_label"] = r["hospital_label"]
    for k in ("gross", "cash", "min_rate", "max_rate", "neg_min", "neg_p25", "neg_median", "neg_p75", "neg_max"):
        if r.get(k) is not None:
            p[k] = _round(r[k])
    for k in ("n_rates", "n_per_diem"):
        if r.get(k):
            p[k] = r[k]
    if r.get("products"):
        p["products"] = dict(sorted(r["products"].items()))
    if r.get("insurers"):
        p["insurers"] = dict(sorted(r["insurers"].items()))
    if r.get("medicare_avg"):
        p["medicare"] = {"avg_paid": _round(r["medicare_avg"]), "patients": r["medicare_n"], "year": r["medicare_year"]}
    if r.get("source_date"):
        p["source_date"] = r["source_date"]
    return p


def _dump(path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, separators=(",", ":"), ensure_ascii=False))


def write_hospitals(con, staged, out) -> None:
    rows = con.execute(f"""
        select h.ccn, h.name, h.address, h.city, h.state, h.zip, h.county, h.hospital_type, h.lat, h.lon,
               list(distinct f.mrf_url) filter (f.mrf_url is not null) as price_files,
               max(f.last_updated_on) as source_date,
               (select count(*) > 0 from code_hosp c where c.ccn = h.ccn and c.n_rates > 0) as has_insurer_rates
        from '{staged / 'hospitals.parquet'}' h left join files f using (ccn)
        group by all order by h.name""").fetchall()
    cols = ["ccn", "name", "address", "city", "state", "zip", "county", "type", "lat", "lon",
            "price_files", "source_date", "has_insurer_rates"]
    _dump(out / "hospitals.json", [dict(zip(cols, r)) for r in rows])
    con.execute("create or replace table hospitals_out (ccn varchar, type varchar, lat double, lon double, source_date varchar)")
    con.executemany("insert into hospitals_out values (?, ?, ?, ?, ?)", [(r[0], r[7], r[8], r[9], r[11]) for r in rows])


def write_codes(con, out) -> int:
    published = f"""code_type not in {CATALOG_ONLY_TYPES}
                     or exists (select 1 from our_labels o where o.code_type = h.code_type and o.code = h.code)"""
    descs = {(t, c): (d, src, n)
             for t, c, d, src, n in con.execute(f"select * from code_desc h where {published}").fetchall()}
    # [type, code, label or null, hospitals]: codes without a label are found by number.
    _dump(out / "codes.json", sorted([[t, c, d, n] for (t, c), (d, _, n) in descs.items()]))
    national = {drg: {"avg_paid": avg, "patients": n, "year": year}
                for drg, avg, n, year in con.execute("select * from medicare_national").fetchall()}
    # Stream the (large) result; no other query may run on `con` until it is consumed.
    cur = con.execute(f"select * from code_hosp h where {published} order by code_type, code, ccn")
    cols = [d[0] for d in cur.description]
    n, key, group = 0, None, []

    def flush():
        t, c = key
        d, src, _ = descs.get(key, (None, None, 0))
        doc = {"type": t, "code": c, "description": d, "description_source": src}
        if t == "MS-DRG" and c in national:
            doc["medicare_national"] = national[c]
        _dump(out / "code" / t / f"{c}.json", doc | {"hospitals": group})

    while batch := cur.fetchmany(50_000):
        for row in batch:
            r = dict(zip(cols, row))
            k = (r["code_type"], r["code"])
            if k != key and key is not None:
                flush()
                n += 1
                group = []
            key = k
            group.append(_price(r))
    if key is not None:
        flush()
        n += 1
    return n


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


def write_services(con, out) -> int:
    catalog = yaml.safe_load((paths.CONFIG / "services.yaml").read_text())["services"]
    hospital_type = dict(con.execute("select ccn, type from hospitals_out").fetchall())
    index = []
    for svc in catalog:
        comps = []
        for comp in svc["components"]:
            codes = [comp["primary"], *comp.get("alternates", [])]
            order = {}
            for i, c in enumerate(codes):
                order.setdefault((c["type"], c["code"]), i)
                if c["type"] == "APR-DRG" and "-" not in c["code"]:
                    order.setdefault((c["type"], f"{c['code']}-1"), i)  # lowest severity
            rows = con.execute("""
                select h.* from code_hosp h
                semi join (select unnest(?::varchar[]) as code_type, unnest(?::varchar[]) as code) w using (code_type, code)
                where h.setting in (?, 'both')""",
                [[t for t, _ in order], [c for _, c in order], comp["setting"]]).fetchall()
            cols = [d[0] for d in con.description]
            # Per hospital: the headline uses the most preferred code the hospital publishes.
            best: dict[str, dict] = {}
            for row in rows:
                r = dict(zip(cols, row))
                rank = order[(r["code_type"], r["code"])]
                if r["ccn"] not in best or rank < best[r["ccn"]]["_rank"]:
                    best[r["ccn"]] = r | {"_rank": rank}
            excluded = set(svc.get("exclude_hospital_types") or [])
            hospitals = [_price(r) | {"code_type": r["code_type"], "code": r["code"]} for r in best.values()
                         if hospital_type.get(r["ccn"]) not in excluded]
            comps.append({"role": comp["role"], "setting": comp["setting"], "codes": codes,
                          "hospitals": sorted(hospitals, key=lambda h: h["ccn"])})
        _dump(out / "service" / f"{svc['id']}.json",
              {k: svc.get(k) for k in ("id", "name", "category", "notes", "not_included", "reviewed")} | {"components": comps})
        index.append({k: svc.get(k) for k in ("id", "name", "synonyms", "category", "reviewed")}
                     | {"hospitals": len({h["ccn"] for c in comps for h in c["hospitals"]})})
    _dump(out / "index.json", {"services": index})
    return len(catalog)


ZCTA_GAZETTEER = "https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2024_Gazetteer/2024_Gaz_zcta_national.zip"


def write_zips(con, out) -> None:
    """ZIP code centers (Census ZCTA gazetteer) within ~30 km of the area's hospitals."""
    import io
    import zipfile

    import httpx

    cached = paths.ensure(paths.RAW / "census") / "zcta_gazetteer.txt"
    if not cached.exists():
        data = httpx.get(ZCTA_GAZETTEER, follow_redirects=True, timeout=120).raise_for_status().content
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            cached.write_bytes(z.read(next(n for n in z.namelist() if n.endswith(".txt"))))
    rows = con.execute(f"""
        with b as (select min(lat) - 0.3 as s, max(lat) + 0.3 as n, min(lon) - 0.4 as w, max(lon) + 0.4 as e
                   from hospitals_out)
        select trim(GEOID), round(INTPTLAT, 4), round(trim(INTPTLONG)::double, 4)
        from read_csv('{cached}', delim = '\t', header = true, types = {{'GEOID': 'VARCHAR'}}), b
        where INTPTLAT between b.s and b.n and trim(INTPTLONG)::double between b.w and b.e""").fetchall()
    _dump(out / "zips.json", {z: [lat, lon] for z, lat, lon in rows})


def write_metro_index() -> None:
    """index/metros.json: every built area, for the website's area picker."""
    metros = []
    for meta in sorted(paths.OUT.glob("*/meta.json")):
        m = json.loads(meta.read_text())
        metros.append({"id": m["id"], "name": m["name"], "bounds": m["bounds"]})
    _dump(paths.OUT / "_index" / "metros.json", metros)


def write_meta(con, metro: Metro, out) -> None:
    s, n, w, e, newest, oldest = con.execute(
        "select min(lat), max(lat), min(lon), max(lon), max(source_date), min(source_date) from hospitals_out"
    ).fetchone()
    _dump(out / "meta.json", {
        "id": metro.id, "name": metro.name, "bounds": [[s, w], [n, e]],
        "data_dates": {"oldest": oldest, "newest": newest},
        "built": datetime.date.today().isoformat(),
    })
