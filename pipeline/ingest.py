"""Step 3: download each price file and normalize it to Parquet.

Every file becomes staged/{metro}/charges/{file_id}.parquet with one schema
(CHARGE_SCHEMA): one row per item x setting x payer/plan, carrying the item's
codes, gross and cash prices, and that payer's negotiated rate. Items with no
payer rows keep a single row with payer_name null.

Files are streamed to disk, parsed, and the raw download deleted (unless
--keep-raw). A small {file_id}.meta.json next to each Parquet records the
source's ETag/Last-Modified so unchanged files are skipped on the next run.
"""

import csv
import gzip
import hashlib
import json
import os
import re
import shutil
import time
import zipfile
import queue
import threading
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from urllib.parse import urlparse
from pathlib import Path

# Each worker process parses one file; cap per-process threads so workers share the CPU.
os.environ.setdefault("POLARS_MAX_THREADS", "4")

import duckdb
import httpx
import polars as pl
import ijson
import pyarrow as pa
import pyarrow.parquet as pq

from . import cms_validate, files, paths, resources
from .discover import USER_AGENT
from .metro import Metro

# Bump a format's version when its parser changes; only files of that format are redone.
PARSER_VERSION = {"csv": 7, "json": 4}  # (multi-document JSON files, e.g. SIH, parse since; files that failed on them retry on their own)  # 7/4: src_row and the raw-row samples for `pipeline qa`
WORKERS = 3
DUCKDB_THREADS = 2
DOWNLOAD_THREADS = 10   # files downloading at once ...
DOWNLOADS_PER_HOST = 3  # ... at most this many from one host
PREFETCH_AHEAD = 14     # downloaded or downloading, waiting for a parser
BATCH_ROWS = 200_000

CHARGE_SCHEMA = pa.schema([
    ("file_id", pa.string()),
    ("description", pa.string()),
    ("codes", pa.list_(pa.struct([("code", pa.string()), ("type", pa.string())]))),
    ("modifiers", pa.string()),
    ("setting", pa.string()),
    ("billing_class", pa.string()),
    ("drug_unit", pa.float64()),
    ("drug_unit_type", pa.string()),
    ("gross", pa.float64()),
    ("cash", pa.float64()),
    ("min", pa.float64()),
    ("max", pa.float64()),
    ("payer_name", pa.string()),
    ("plan_name", pa.string()),
    ("negotiated_dollar", pa.float64()),
    ("negotiated_percentage", pa.float64()),
    ("negotiated_algorithm", pa.string()),
    ("methodology", pa.string()),
    ("median_amount", pa.float64()),
    ("p10_amount", pa.float64()),
    ("p90_amount", pa.float64()),
    ("allowed_count", pa.string()),
    ("notes", pa.string()),
    ("src_row", pa.int64()),  # which item (JSON) or data row (CSV) of the file this came from; see sampling below
])


def file_id(url: str) -> str:
    return hashlib.sha1(url.encode()).hexdigest()[:12]


# --- download -------------------------------------------------------------------

def download(url: str, dest_dir: Path) -> tuple[Path, int]:
    """Stream url to disk and unwrap gzip/zip. Returns (plain file path, bytes downloaded).

    Large files from some hosts (HCA's Azure storage) get their connection reset partway. A dropped download resumes
    from where it stopped (HTTP Range) up to a few times, instead of starting a multi-gigabyte file over."""
    raw = dest_dir / "download"
    # Fetch into a temporary file; the kept files are replaced only if their bytes changed (files.py), so `push`
    # doesn't upload an unchanged re-download again.
    part = files.tmp_path(raw)
    try:
        return _fetch_and_unwrap(url, dest_dir, raw, part)
    finally:
        part.unlink(missing_ok=True)


def _fetch_and_unwrap(url: str, dest_dir: Path, raw: Path, part: Path) -> tuple[Path, int]:
    if url.startswith("manual:"):   # downloaded by hand into data/raw/manual/ (see discover.manual_path)
        shutil.copyfile(paths.RAW / "manual" / url.removeprefix("manual:"), part)
    else:
        agent = USER_AGENT
        expected = None
        with httpx.Client(follow_redirects=True, timeout=httpx.Timeout(60, read=300)) as client:
            for attempt in range(8):
                have = part.stat().st_size
                headers = {"User-Agent": agent} | ({"Range": f"bytes={have}-"} if have else {})
                try:
                    with client.stream("GET", url, headers=headers) as resp:
                        if resp.status_code == 416 and have:   # asked for bytes past the end: already complete
                            break
                        resp.raise_for_status()
                        resumed = resp.status_code == 206 and have > 0
                        if expected is None and resp.headers.get("content-encoding", "") in ("", "identity"):
                            if resumed and "/" in resp.headers.get("content-range", ""):
                                expected = int(resp.headers["content-range"].rsplit("/", 1)[1])
                            elif not resumed and resp.headers.get("content-length", "").isdigit():
                                expected = int(resp.headers["content-length"])
                        with part.open("ab" if resumed else "wb") as f:   # a server that ignored Range sends it all again
                            for chunk in resp.iter_bytes(1 << 20):  # decodes HTTP content-encoding
                                f.write(chunk)
                except (httpx.ReadError, httpx.RemoteProtocolError, httpx.ReadTimeout, httpx.ConnectError):
                    if attempt == 7:
                        raise
                    continue
                if expected is None or part.stat().st_size >= expected:
                    break
            else:
                raise httpx.ReadError(f"download incomplete after 8 attempts ({part.stat().st_size} of {expected} bytes)")
    n = part.stat().st_size
    with part.open("rb") as f:
        magic = f.read(4)
    if magic[:2] == b"\x1f\x8b":
        plain = dest_dir / "payload"
        with gzip.open(part) as src, files.atomic_open(plain) as dst:
            shutil.copyfileobj(src, dst, 1 << 20)
        raw.unlink(missing_ok=True)   # only the unwrapped file is kept
        return plain, n
    if magic == b"PK\x03\x04":
        with zipfile.ZipFile(part) as z:
            member = max((i for i in z.infolist() if not i.is_dir()), key=lambda i: i.file_size)
            plain = dest_dir / "payload"
            with z.open(member) as src, files.atomic_open(plain) as dst:
                shutil.copyfileobj(src, dst, 1 << 20)
        raw.unlink(missing_ok=True)
        return plain, n
    files.replace_if_changed(part, raw)
    return raw, n


def sniff(path: Path) -> str:
    with path.open("rb") as f:
        head = f.read(4096).lstrip(b"\xef\xbb\xbf \t\r\n")
    if head[:1] in (b"{", b"["):
        return "json"
    if head[:1] == b"<":
        return "html"
    return "csv"


# --- CSV (tall and wide) ---------------------------------------------------------

def norm_col(name: str) -> str:
    """'STANDARD_CHARGE | AETNA | PPO  | NEGOTIATED_DOLLAR' -> 'standard_charge|aetna|ppo|negotiated_dollar'."""
    return "|".join(re.sub(r"\s+", " ", p).strip() for p in name.split("|")).lower()


def _q(col: str) -> str:
    return '"' + col.replace('"', '""') + '"'


def _num(col: str | None) -> str:
    if not col:
        return "null::double"
    return f"try_cast(regexp_replace(trim({_q(col)}), '[$,\\s]', '', 'g') as double)"


def _str(col: str | None) -> str:
    return f"nullif(trim({_q(col)}), '')" if col else "null::varchar"


_PAYER_FIELDS = {
    # normalized field name -> output column
    "negotiated_dollar": "negotiated_dollar",
    "negotiated_percentage": "negotiated_percentage",
    "negotiated_algorithm": "negotiated_algorithm",
    "methodology": "methodology",
    "median_amount": "median_amount",
    "estimated_amount": "median_amount",  # v2 name
    "10th_percentile": "p10_amount",
    "90th_percentile": "p90_amount",
    "count": "allowed_count",
    "additional_payer_notes": "notes",
}
_NUMERIC = {"negotiated_dollar", "negotiated_percentage", "median_amount", "p10_amount", "p90_amount"}


def count_lines(path: Path) -> int:
    n = 0
    with path.open("rb") as f:
        while chunk := f.read(1 << 24):
            n += chunk.count(b"\n")
    return n


def csv_to_parquet(path: Path, dest: Path, con: duckdb.DuckDBPyConnection) -> str:
    """Convert a price CSV (rows 1-2: file header, row 3: column names) to all-text Parquet.

    Polars is ~50x faster on wide files but can't split files whose quoted fields contain
    newlines; DuckDB handles those, in parallel if it can and single-threaded if it must.
    Short rows are padded with nulls in every path (dropping them would lose prices).
    Returns the reader used.
    """
    with path.open("rb") as f:
        head = [f.readline(65536).decode("utf-8", "replace").lower() for _ in range(6)]
    first = head[0]
    # CMS files have two rows of file header before the column names; a plain chargemaster export starts with them.
    lead = 0 if ("charge amount" in first and "hospital_name" not in first) else 2
    # Some files carry stray lines above the header (Sharon Regional: a file name): the header starts at "hospital_name".
    junk = next((i for i, line in enumerate(head) if line.lstrip("\ufeff").startswith("hospital_name")), 0)
    lead += junk
    try:
        pl.scan_csv(path, skip_rows=lead, infer_schema=False, truncate_ragged_lines=True,
                    encoding="utf8-lossy", low_memory=True).sink_parquet(dest, compression="zstd")
        # Polars can silently return 0 rows on a malformed header (e.g. a stray trailing quote like Mercy's `count_internal"`).
        if pq.read_metadata(dest).num_rows > 0:
            return "polars"
        dest.unlink(missing_ok=True)
    except pl.exceptions.PolarsError:
        dest.unlink(missing_ok=True)

    with path.open(newline="", encoding="utf-8-sig", errors="replace") as f:
        reader = csv.reader(f)
        for _ in range(lead):
            next(reader)
        header = next(reader)
    names, seen = [], set()
    for i, h in enumerate(header):
        h = h.strip() or f"column{i}"
        while h in seen:
            h += "_dup"
        seen.add(h)
        names.append(h)
    columns = "{" + ", ".join(f"'{n.replace(chr(39), chr(39) * 2)}': 'VARCHAR'" for n in names) + "}"
    # Sniffing is off: it can mistake "|" (used in column names) for the delimiter.
    opts = (f"auto_detect = false, columns = {columns}, delim = ',', quote = '\"', escape = '\"', "
            f"skip = {lead + 1}, header = false, strict_mode = false, ignore_errors = true, null_padding = true, "
            "max_line_size = 16777216")
    copy = f"copy (select * from read_csv('{path}', {{opts}})) to '{dest}' (format parquet, compression zstd)"
    try:
        con.execute(copy.format(opts=opts))
        return "duckdb"
    except duckdb.Error as e:
        if "quoted new line" not in str(e):
            raise
    con.execute(copy.format(opts=opts + ", parallel = false"))
    return "duckdb-serial"


def parse_csv(path: Path, fid: str, out: Path, con: duckdb.DuckDBPyConnection) -> tuple[int, str]:
    staged = out.with_suffix(".src.parquet")
    reader = csv_to_parquet(path, staged, con)
    con.execute(f"create or replace temp view src as select * exclude (file_row_number), file_row_number as __src_row "
                f"from read_parquet('{staged}', file_row_number = true)")
    raw_cols = [r[0] for r in con.execute("describe src").fetchall() if r[0] != "__src_row"]
    col = {}  # normalized -> original (first wins)
    for c in raw_cols:
        col.setdefault(norm_col(c), c)
    g = col.get
    if "description" not in col and {"name", "charge amount"} <= set(col):
        # A plain chargemaster export, not the CMS layout: one gross charge per line, no insurer rates (Saint Anthony).
        # Its own codes (mnemonic, revenue code) and, where it has them, the CPT/HCPCS in "alternate code".
        cols = ", ".join(_q(f.name) for f in CHARGE_SCHEMA)
        alt, alt_type = g("alternate code"), g("alternate code type")
        parts = [f"{{'code': {_str(g('mnemonic'))}, 'type': 'CDM'}}" if g("mnemonic") else None,
                 f"{{'code': {_str(g('subcategory'))}, 'type': 'RC'}}" if g("subcategory") else None,
                 f"{{'code': {_str(alt)}, 'type': upper({_str(alt_type)})}}" if alt and alt_type else None]
        codes = "list_filter([" + ", ".join(p for p in parts if p) + "], lambda x: x.code is not null)"
        sql = f"""select '{fid}' as file_id, __src_row::bigint as src_row, {_str(g('name'))} as description, {codes} as codes,
                   null::varchar as modifiers, null::varchar as setting, null::varchar as billing_class, null::double as drug_unit,
                   null::varchar as drug_unit_type, {_num(g('charge amount'))} as gross, null::double as cash, null::double as min,
                   null::double as max, null::varchar as payer_name, null::varchar as plan_name, null::double as negotiated_dollar,
                   null::double as negotiated_percentage, null::varchar as negotiated_algorithm, null::varchar as methodology,
                   null::double as median_amount, null::double as p10_amount, null::double as p90_amount,
                   null::varchar as allowed_count, null::varchar as notes from src"""
        con.execute(f"copy (select {cols} from ({sql}) where description is not null or len(codes) > 0) "
                    f"to '{out}' (format parquet, compression zstd, row_group_size {BATCH_ROWS})")
        try:
            sample_csv(con, fid, out, staged)
        except Exception as e:
            print(f"  (no sample for {fid}: {e})", flush=True)
        staged.unlink(missing_ok=True)
        return con.execute(f"select count(*) from '{out}'").fetchone()[0], reader
    if "description" not in col:
        raise ValueError(f"non-standard layout (columns: {', '.join(raw_cols[:6])}...)")

    code_idx = sorted({int(m.group(1)) for c in col if (m := re.fullmatch(r"code\|(\d+)", c))})
    codes = "list_filter([" + ", ".join(
        f"{{'code': {_str(g(f'code|{i}'))}, 'type': upper({_str(g(f'code|{i}|type'))})}}" for i in code_idx
    ) + "], lambda x: x.code is not null)" if code_idx else "[]"

    common = f"""
        '{fid}' as file_id,
        __src_row::bigint as src_row,
        {_str(g('description'))} as description,
        {codes} as codes,
        {_str(g('modifiers'))} as modifiers,
        lower({_str(g('setting'))}) as setting,
        lower({_str(g('billing_class'))}) as billing_class,
        {_num(g('drug_unit_of_measurement'))} as drug_unit,
        {_str(g('drug_type_of_measurement'))} as drug_unit_type,
        {_num(g('standard_charge|gross'))} as gross,
        {_num(g('standard_charge|discounted_cash'))} as cash,
        {_num(g('standard_charge|min'))} as min,
        {_num(g('standard_charge|max'))} as max"""

    if "payer_name" in col:  # tall
        payer = f"""
            {_str(g('payer_name'))} as payer_name,
            {_str(g('plan_name'))} as plan_name,
            {_num(g('standard_charge|negotiated_dollar'))} as negotiated_dollar,
            {_num(g('standard_charge|negotiated_percentage'))} as negotiated_percentage,
            {_str(g('standard_charge|negotiated_algorithm'))} as negotiated_algorithm,
            lower({_str(g('standard_charge|methodology'))}) as methodology,
            {_num(g('median_amount') or g('estimated_amount'))} as median_amount,
            {_num(g('10th_percentile'))} as p10_amount,
            {_num(g('90th_percentile'))} as p90_amount,
            {_str(g('count'))} as allowed_count,
            concat_ws(' | ', {_str(g('additional_generic_notes'))}, {_str(g('additional_payer_notes'))}) as notes"""
        sql = f"select {common}, {payer} from src"
    else:  # wide: payer/plan are encoded in column names
        plans: dict[tuple[str, str], dict[str, str]] = {}
        for n, orig in col.items():
            parts = n.split("|")
            if parts[0] == "standard_charge" and len(parts) == 4 and parts[3] in _PAYER_FIELDS:
                key, field = (parts[1], parts[2]), parts[3]
            elif len(parts) == 3 and parts[0] in _PAYER_FIELDS:
                key, field = (parts[1], parts[2]), parts[0]
            else:
                continue
            plans.setdefault(key, {})[_PAYER_FIELDS[field]] = orig
        # Keep the file's original payer/plan spelling from the raw header.
        display = {}
        for orig in raw_cols:
            parts = [p.strip() for p in orig.split("|")]
            if len(parts) == 4 and parts[0].lower() == "standard_charge":
                display.setdefault((re.sub(r"\s+", " ", parts[1]).lower(), re.sub(r"\s+", " ", parts[2]).lower()),
                                   (parts[1], parts[2]))

        lit = lambda v: "'" + v.replace("'", "''") + "'"

        def rate_exprs(fields):
            vals = {o: (_num(fields.get(o)) if o in _NUMERIC else _str(fields.get(o)))
                    for o in sorted(set(_PAYER_FIELDS.values()))}
            vals["methodology"] = f"lower({vals['methodology']})"
            has_rate = " or ".join(f"{vals[k]} is not null"
                                   for k in ("negotiated_dollar", "negotiated_percentage", "negotiated_algorithm"))
            return vals, has_rate

        generic = _str(g("additional_generic_notes"))
        no_payer = f"""select {common}, null::varchar as payer_name, null::varchar as plan_name,
                      null::double as negotiated_dollar, null::double as negotiated_percentage,
                      null::varchar as negotiated_algorithm, null::varchar as methodology,
                      null::double as median_amount, null::double as p10_amount, null::double as p90_amount,
                      null::varchar as allowed_count, {generic} as notes from src"""
        if plans:
            # One pass per plan over the columnar staging file: a single query building a list of
            # ~100 payer structs per row runs out of memory on 2 GB files.
            parts, any_rate = [], []
            for key, fields in plans.items():
                name, plan = display.get(key, key)
                vals, has_rate = rate_exprs(fields)
                any_rate.append(f"({has_rate})")
                parts.append(f"""select {common}, {lit(name)} as payer_name, {lit(plan)} as plan_name,
                    {vals['negotiated_dollar']} as negotiated_dollar, {vals['negotiated_percentage']} as negotiated_percentage,
                    {vals['negotiated_algorithm']} as negotiated_algorithm, {vals['methodology']} as methodology,
                    {vals['median_amount']} as median_amount, {vals['p10_amount']} as p10_amount,
                    {vals['p90_amount']} as p90_amount, {vals['allowed_count']} as allowed_count,
                    concat_ws(' | ', {generic}, {vals['notes']}) as notes
                    from src where {has_rate}""")
            parts.append(f"{no_payer} where not ({' or '.join(any_rate)})")
            sql = "\nunion all\n".join(parts)
        else:
            sql = no_payer

    cols = ", ".join(_q(f.name) for f in CHARGE_SCHEMA)
    copy = f"""copy (select {cols} from ({sql}) where description is not null or len(codes) > 0)
               to '{out}' (format parquet, compression zstd, row_group_size {BATCH_ROWS})"""
    con.execute(copy)
    try:
        sample_csv(con, fid, out, staged)
    except Exception as e:  # sampling must never fail a file
        print(f"  (no sample for {fid}: {e})", flush=True)
    staged.unlink(missing_ok=True)
    return con.execute(f"select count(*) from '{out}'").fetchone()[0], reader


# --- JSON -----------------------------------------------------------------------

def _f(v):
    if v is None or v == "":
        return None
    try:
        return float(str(v).replace("$", "").replace(",", "").strip())
    except ValueError:
        return None


def _s(v):
    if v is None:
        return None
    s = (", ".join(map(str, v)) if isinstance(v, list) else str(v)).strip()
    return s or None


def _documents(f, chunk=8 << 20):
    """Top-level JSON values one after another in a stream (some hospitals' files are one whole document per item,
    thousands in a row, which a streaming parser for a single document rejects). Small documents, so plain `json`."""
    import codecs
    dec, text, pos = json.JSONDecoder(), "", 0
    utf8 = codecs.getincrementaldecoder("utf-8")(errors="replace")
    eof = False
    while True:
        while pos < len(text) and text[pos] in " \t\r\n\ufeff":
            pos += 1
        if pos >= len(text):
            if eof:
                return
            text, pos = utf8.decode(f.read(chunk)), 0
            eof = not text
            continue
        try:
            obj, end = dec.raw_decode(text, pos)
        except json.JSONDecodeError:
            more = f.read(chunk)
            if not more:
                raise
            text, pos = text[pos:] + utf8.decode(more), 0
            continue
        yield obj
        pos = end


def json_rows(fid: str, f, sampler=None, multi: bool = False):
    if multi:
        items = (item for doc in _documents(FixEscapes(f)) for item in doc.get("standard_charge_information") or [])
    else:
        items = ijson.items(f, "standard_charge_information.item", use_float=True)
    for i, item in enumerate(items):
        rows = list(_item_rows(fid, i, item))
        if sampler:
            sampler.see(i, item, rows)
        yield from rows


def _item_rows(fid: str, i: int, item: dict):
    codes = [{"code": _s(c.get("code")), "type": (_s(c.get("type")) or "").upper() or None}
             for c in item.get("code_information") or [] if c.get("code") not in (None, "")]
    drug = item.get("drug_information") or {}
    base = {
        "file_id": fid,
        "src_row": i,
        "description": _s(item.get("description")),
        "codes": codes,
        "drug_unit": _f(drug.get("unit")),
        "drug_unit_type": _s(drug.get("type")),
    }
    for sc in item.get("standard_charges") or []:
        row = base | {
            "modifiers": _s(sc.get("modifier_code") or item.get("modifier_code")),
            "setting": (_s(sc.get("setting")) or "").lower() or None,
            "billing_class": (_s(sc.get("billing_class")) or "").lower() or None,
            "gross": _f(sc.get("gross_charge")),
            "cash": _f(sc.get("discounted_cash")),
            "min": _f(sc.get("minimum")),
            "max": _f(sc.get("maximum")),
        }
        generic = _s(sc.get("additional_generic_notes"))
        payers = sc.get("payers_information") or []
        if not payers:
            yield row | {"notes": generic}
        for p in payers:
            yield row | {
                "payer_name": _s(p.get("payer_name")),
                "plan_name": _s(p.get("plan_name")),
                "negotiated_dollar": _f(p.get("standard_charge_dollar")),
                "negotiated_percentage": _f(p.get("standard_charge_percentage")),
                "negotiated_algorithm": _s(p.get("standard_charge_algorithm")),
                "methodology": (_s(p.get("methodology")) or "").lower() or None,
                "median_amount": _f(p.get("median_amount", p.get("estimated_amount"))),
                "p10_amount": _f(p.get("10th_percentile")),
                "p90_amount": _f(p.get("90th_percentile")),
                "allowed_count": _s(p.get("count")),
                "notes": " | ".join(x for x in (generic, _s(p.get("additional_payer_notes"))) if x) or None,
            }


# --- row samples for `pipeline qa` ----------------------------------------------------
# The raw download is deleted after parsing, so this is the only time a parsed row can be put next to the raw
# cells it came from. Per file: two seeded random items and the lowest and the highest negotiated/list ratio,
# saved as staged/{metro}/qa/{file_id}.json: {"format", "samples": [{"kind", "src_row", "raw", "parsed"}]}.
# `pipeline qa` checks that every parsed number appears among the raw cells (a mismatch is a mapping bug).

SAMPLE_PARSED_ROWS = 60   # parsed rows kept per sampled item
SAMPLE_RAW_CELLS = 600    # non-empty raw cells kept per sampled CSV row
SAMPLE_RAW_BYTES = 2_000_000


def _week() -> str:
    import datetime
    return datetime.date.today().strftime("%G-W%V")


def qa_dir(charges_dir: Path) -> Path:
    return paths.ensure(charges_dir.parent / "qa")


class JsonSampler:
    def __init__(self, fid: str):
        import random
        self.rng = random.Random(f"{fid}{_week()}")
        self.random: list[tuple[int, dict, list]] = []   # reservoir of 2
        self.n = 0
        self.lo = self.hi = None   # (ratio, i, item, rows)

    def see(self, i, item, rows):
        self.n += 1
        if len(self.random) < 2:
            self.random.append((i, item, rows))
        elif (j := self.rng.randrange(self.n)) < 2:
            self.random[j] = (i, item, rows)
        ratios = [r["negotiated_dollar"] / r["gross"] for r in rows
                  if (r.get("negotiated_dollar") or 0) > 0 and (r.get("gross") or 0) > 0]
        if ratios:
            if self.lo is None or min(ratios) < self.lo[0]:
                self.lo = (min(ratios), i, item, rows)
            if self.hi is None or max(ratios) > self.hi[0]:
                self.hi = (max(ratios), i, item, rows)

    def dump(self, dest: Path):
        samples = []
        for kind, picked in (("random", self.random), ("low", [self.lo[1:]] if self.lo else []), ("high", [self.hi[1:]] if self.hi else [])):
            for i, item, rows in picked:
                raw = json.dumps(item, separators=(",", ":"), default=str)
                truncated = len(raw) > SAMPLE_RAW_BYTES
                if truncated:
                    raw = raw[:SAMPLE_RAW_BYTES]
                samples.append({"kind": kind, "src_row": i, "raw": raw, "truncated": truncated, "parsed": rows[:SAMPLE_PARSED_ROWS]})
        dest.write_text(json.dumps({"format": "json", "week": _week(), "samples": samples}, default=str))


def _cell_numbers(values) -> list[float]:
    out = set()
    for v in values:
        try:
            out.add(float(re.sub(r"[$,\s]", "", str(v))))
        except ValueError:
            pass
    return sorted(out)


def sample_csv(con, fid: str, parsed: Path, staged: Path) -> None:
    salt = f"{fid}{_week()}"
    r = con.execute(f"""
        select arg_min(src_row, hash(src_row::varchar || coalesce(negotiated_dollar::varchar, '') || '{salt}a')),
               arg_min(src_row, hash(src_row::varchar || coalesce(negotiated_dollar::varchar, '') || '{salt}b')),
               arg_min(src_row, negotiated_dollar / gross) filter (negotiated_dollar > 0 and gross > 0),
               arg_max(src_row, negotiated_dollar / gross) filter (negotiated_dollar > 0 and gross > 0)
        from '{parsed}'""").fetchone()
    picks = [(k, v) for k, v in zip(("random", "random", "low", "high"), r) if v is not None]
    samples = []
    for kind, row_id in picks:
        cells = con.execute(f"select * exclude (file_row_number) from read_parquet('{staged}', file_row_number = true) "
                            f"where file_row_number = {row_id}").fetchall()
        if not cells:
            continue
        names = [d[0] for d in con.description]
        full = {n: v for n, v in zip(names, cells[0]) if v not in (None, "")}
        raw = dict(list(full.items())[:SAMPLE_RAW_CELLS])
        nums = _cell_numbers(full.values())   # every number in the row, however many columns it has (the check needs only these)
        res = con.execute(f"select * from '{parsed}' where src_row = {row_id} limit {SAMPLE_PARSED_ROWS}")
        pnames = [d[0] for d in res.description]
        rows = [dict(zip(pnames, x)) for x in res.fetchall()]
        samples.append({"kind": kind, "src_row": row_id, "raw": raw, "nums": nums, "truncated": False, "parsed": rows})
    (qa_dir(parsed.parent) / f"{fid}.json").write_text(json.dumps({"format": "csv", "week": _week(), "samples": samples}, default=str))


class FixEscapes:
    """Wraps a binary file and doubles any backslash JSON does not allow (a Windows path or regex pasted into a string:
    "C:\\data"), which some hospitals' files contain and which stops a strict parser. Valid escapes are left alone."""
    _BAD = re.compile(rb"\\(.|$)", re.S)

    def __init__(self, f):
        self.f, self.carry = f, b""

    def read(self, n=-1):
        chunk = self.carry + self.f.read(n if n and n > 0 else 1 << 20)
        self.carry = b""
        if chunk.endswith(b"\\") and (len(chunk) - len(chunk.rstrip(b"\\"))) % 2 == 1:   # a lone backslash: its partner is next
            chunk, self.carry = chunk[:-1], b"\\"
        return self._BAD.sub(lambda m: m.group(0) if m.group(1) in b'"\\/bfnrtu' and m.group(1) else b"\\\\" + m.group(1), chunk)


def parse_json(path: Path, fid: str, out: Path, multi: bool = False) -> int:
    n, batch = 0, []
    sampler = JsonSampler(fid)
    with path.open("rb") as f, pq.ParquetWriter(out, CHARGE_SCHEMA, compression="zstd") as w:
        if f.read(3) != b"\xef\xbb\xbf":  # skip a UTF-8 byte-order mark
            f.seek(0)
        for row in json_rows(fid, f, sampler, multi):
            batch.append(row)
            if len(batch) >= BATCH_ROWS:
                w.write_table(pa.Table.from_pylist(batch, CHARGE_SCHEMA))
                n += len(batch)
                batch = []
        if batch:
            w.write_table(pa.Table.from_pylist(batch, CHARGE_SCHEMA))
            n += len(batch)
    try:
        sampler.dump(qa_dir(out.parent) / f"{fid}.json")
    except Exception as e:  # sampling must never fail a file
        print(f"  (no sample for {fid}: {e})", flush=True)
    return n


# --- orchestration --------------------------------------------------------------

def prefetch(url: str, work: Path) -> None:
    """Download `url` ahead of its turn to be parsed (see run); `_parse_file` picks the result up from `ready.json`."""
    (work / "ready.json").unlink(missing_ok=True)
    plain, n = download(url, work)
    (work / "ready.json").write_text(json.dumps({"url": url, "plain": plain.name, "download_bytes": n}))


def _parse_file(url: str, fid: str, work: Path, tmp: Path, meta: dict, run_cms_validate: bool = True) -> None:
    """Download one file (unless already prefetched) and parse it to `tmp`, recording what was learned in `meta`."""
    ready = work / "ready.json"
    got = json.loads(ready.read_text()) if ready.exists() else {}
    if got.get("url") == url and (work / got["plain"]).exists():
        plain, meta["download_bytes"] = work / got["plain"], got["download_bytes"]
    else:
        plain, meta["download_bytes"] = download(url, work)
    meta["payload_bytes"] = plain.stat().st_size
    meta["format"] = sniff(plain)
    meta["parser_version"] = PARSER_VERSION.get(meta["format"])
    if meta["format"] == "json":
        try:
            meta["rows"] = parse_json(plain, fid, tmp)
        except ijson.JSONError:
            tmp.unlink(missing_ok=True)
            meta["rows"] = parse_json(plain, fid, tmp, multi=True)   # many documents in a row, or a stray backslash in a string
            meta["multi_document_json"] = True
    elif meta["format"] == "csv":
        con = duckdb.connect(config={"threads": DUCKDB_THREADS, "memory_limit": resources.gb(resources.INGEST_SHARE / max(1, int(os.environ.get("PIPELINE_WORKERS", WORKERS))), 0.5),
                                     "temp_directory": str(work / "duckdb_tmp")})
        con.execute("set enable_progress_bar = false")
        con.execute("set preserve_insertion_order = false")  # lets COPY stream instead of buffer
        meta["rows"], meta["reader"] = parse_csv(plain, fid, tmp, con)
        meta["lines"] = count_lines(plain)  # rows well below lines means dropped rows
        con.close()
    else:
        raise ValueError(f"not a price file ({meta['format']})")
    if not meta["rows"]:
        raise ValueError("no price rows found in the file")
    # Run CMS's official schema validator while the raw file is still on disk (zero extra bandwidth).
    if run_cms_validate and cms_validate.available():
        res = cms_validate.validate_file(plain, meta["format"])
        if res is not None:
            meta["cms_validator"] = res


COMPACT_ORDER = "codes[1].code, payer_name, plan_name"   # similar rows side by side: far smaller Parquet


def compact(path: Path, tmp_dir: Path, share: float | None = None) -> None:
    """Rewrite a charges Parquet sorted and compressed harder, without `src_row` (only needed while the raw-row samples are
    taken). A 310 MB file becomes about 125 MB; the rows are the same."""
    share = share or resources.INGEST_SHARE / max(1, int(os.environ.get("PIPELINE_WORKERS", WORKERS)))   # a share of RAM, split among workers
    con = duckdb.connect(config={"threads": 4, "memory_limit": resources.gb(share, 0.5), "temp_directory": str(tmp_dir)})
    con.execute("set max_temp_directory_size = '60GB'")
    cols = {r[0] for r in con.execute(f"describe select * from '{path}'").fetchall()}
    drop = " exclude (src_row)" if "src_row" in cols else ""
    out = path.with_suffix(".compact.parquet")
    con.execute(f"copy (select *{drop} from '{path}' order by {COMPACT_ORDER}) to '{out}' "
                f"(format parquet, compression zstd, compression_level 19, row_group_size 1000000)")
    con.close()
    out.replace(path)


def compact_all(metros: list[Metro]) -> None:
    """Compact the charges files already staged (`pipeline compact`). Each file keeps its modified time, so the derived rates
    and caches built from it stay valid: the rows are unchanged."""
    todo = []
    for metro in metros:
        for meta_file in sorted((paths.STAGED / metro.id / "charges").glob("*.meta.json")):
            meta = json.loads(meta_file.read_text())
            pq_file = meta_file.with_name(meta_file.name.removesuffix(".meta.json") + ".parquet")
            if not meta.get("error") and not meta.get("compact") and pq_file.exists():
                todo.append((meta_file, pq_file, meta))
    before = sum(p.stat().st_size for _, p, _ in todo)
    print(f"compact: {len(todo)} charges files, {before / 1e9:.1f} GB", flush=True)
    for i, (meta_file, pq_file, meta) in enumerate(todo, 1):
        st = pq_file.stat()
        tmp_dir = paths.ensure(paths.DATA / "tmp" / "compact")
        compact(pq_file, tmp_dir, share=0.5)   # nothing else runs: half the RAM
        os.utime(pq_file, ns=(st.st_atime_ns, st.st_mtime_ns))
        meta |= {"compact": True, "parquet_bytes": pq_file.stat().st_size}
        meta_file.write_text(json.dumps(meta, indent=1))
        if i % 25 == 0 or i == len(todo):
            print(f"  [{i}/{len(todo)}] {sum(p.stat().st_size for _, p, _ in todo[:i]) / 1e9:.1f} of {before / 1e9:.1f} GB so far (was)", flush=True)
    after = sum(p.stat().st_size for _, p, _ in todo)
    print(f"compact: {before / 1e9:.1f} GB -> {after / 1e9:.1f} GB", flush=True)


def ingest_one(src: dict, charges_dir: str, raw_dir: str, keep_raw: bool, run_cms_validate: bool = True) -> dict:
    fid = file_id(src["mrf_url"])
    out = Path(charges_dir) / f"{fid}.parquet"
    work = paths.ensure(Path(raw_dir) / fid)
    meta = {"file_id": fid,
            **{k: src[k] for k in ("mrf_url", "etag", "last_modified", "content_length", "last_updated_on")}}
    t0 = time.time()
    tmp = out.with_suffix(".tmp.parquet")
    meta_file = Path(charges_dir) / f"{fid}.meta.json"
    old_meta = json.loads(meta_file.read_text()) if meta_file.exists() and out.exists() else None
    # The preferred file (JSON, when a hospital posts both) first; if it cannot be downloaded or parsed, its other format.
    urls = [src["mrf_url"]] + ([src["alt_url"]] if src.get("alt_url") else [])
    errors = []
    try:
        for url in urls:
            try:
                _parse_file(url, fid, work, tmp, meta, run_cms_validate=run_cms_validate)
            except Exception as e:  # one bad file must not stop the run
                tmp.unlink(missing_ok=True)
                tmp.with_suffix(".src.parquet").unlink(missing_ok=True)
                errors.append(f"{url.rsplit('/', 1)[-1][:60]}: {type(e).__name__}: {e}"[:300])
                continue
            compact(tmp, paths.ensure(Path(raw_dir) / "_tmp"))
            tmp.replace(out)
            meta["compact"] = True
            meta["parquet_bytes"] = out.stat().st_size
            meta["error"] = ""
            if errors:   # `pipeline qa` flags it (FALLBACK_USED)
                meta |= {"fallback_used": True, "used_url": url, "primary_error": errors[0]}
            break
        else:
            error = " | ".join(errors)[:500]
            if old_meta and not old_meta.get("error"):
                # Keep the last good rows rather than drop the hospital: marked stale, so `pipeline qa` flags it (STALE_DATA)
                # and the next run tries again. Without an earlier good copy there is nothing to keep.
                meta = old_meta | {"restored_from_backup": True, "last_error": error,
                                   "stale_since": old_meta.get("stale_since") or time.strftime("%Y-%m-%d")}
            else:
                out.unlink(missing_ok=True)
                meta["error"] = error
    finally:
        if not keep_raw:
            shutil.rmtree(work, ignore_errors=True)
    meta["seconds"] = round(time.time() - t0, 1)
    meta_file.write_text(json.dumps(meta, indent=1))
    return meta


def is_current(src: dict, meta_path: Path) -> bool:
    if not meta_path.exists():
        return False
    meta = json.loads(meta_path.read_text())
    if meta.get("error") or meta.get("restored_from_backup") or meta.get("parser_version") != PARSER_VERSION.get(meta.get("format")):
        return False
    # Compare whichever validators the server gave us; with none, trust the file's own date.
    keys = [k for k in ("etag", "last_modified", "content_length") if src.get(k)] or ["last_updated_on"]
    return all(meta.get(k) == src.get(k) for k in keys)


def run(metro: Metro, keep_raw: bool = False, force: bool = False, workers: int = WORKERS, run_cms_validate: bool = True) -> None:
    run_many([metro], keep_raw=keep_raw, force=force, workers=workers, run_cms_validate=run_cms_validate)


def _todo(metro: Metro, force: bool) -> tuple[list[dict], Path, Path, int]:
    staged = paths.STAGED / metro.id
    charges = paths.ensure(staged / "charges")
    raw = paths.ensure(paths.RAW / metro.id / "mrf")
    con = duckdb.connect()
    has_alt = "alt_url" in {r[0] for r in con.execute(f"describe select * from '{staged / 'mrf_index.parquet'}'").fetchall()}
    sources = [dict(zip(("mrf_url", "etag", "last_modified", "content_length", "last_updated_on", "alt_url"), r))
               for r in con.execute(f"""
                   select mrf_url, any_value(etag), any_value(last_modified), any_value(content_length),
                          any_value(last_updated_on), {'any_value(alt_url)' if has_alt else 'null::varchar'}
                   from '{staged / 'mrf_index.parquet'}' where http_status = 200 group by mrf_url
                   order by any_value(content_length) desc nulls first""").fetchall()]
    todo = [s for s in sources if force or not is_current(s, charges / f"{file_id(s['mrf_url'])}.meta.json")]
    return todo, charges, raw, len(sources)


def run_many(metros: list[Metro], keep_raw: bool = False, force: bool = False, workers: int = WORKERS, run_cms_validate: bool = True) -> None:
    """Ingest one or more regions as a single pipeline. Downloads go region by region, in the order given, and a file is parsed
    as soon as it has arrived, so while the second region downloads the first is already being parsed. (Regions can instead
    run on separate machines: each ingest only writes under data/staged/{region}; see `stage-push` / `stage-pull`.)"""
    jobs = []   # (metro, source, charges dir, raw dir)
    for metro in metros:
        todo, charges, raw, total = _todo(metro, force)
        print(f"ingest {metro.id}: {len(todo)} of {total} files need fetching ({total - len(todo)} unchanged)")
        jobs += [(metro, s, charges, raw) for s in todo]

    t0 = time.time()
    os.environ["PIPELINE_WORKERS"] = str(workers)  # workers inherit it to split the memory share
    # Downloads wait on the network, parsing on the CPU: download many files at once (a few per host, so no host is hammered)
    # and hand each to a parser process as soon as it has arrived. At most PREFETCH_AHEAD files wait on disk for a parser.
    host_slots: dict[str, threading.Semaphore] = {}
    ahead = threading.Semaphore(PREFETCH_AHEAD)
    finished: queue.Queue = queue.Queue()

    def fetch(job: tuple) -> None:
        metro, s, charges, raw = job
        host = urlparse(s["mrf_url"]).netloc
        slot = host_slots.setdefault(host, threading.Semaphore(DOWNLOADS_PER_HOST))
        ahead.acquire()
        try:
            if not s["mrf_url"].startswith("manual:"):
                with slot:
                    prefetch(s["mrf_url"], paths.ensure(raw / file_id(s["mrf_url"])))
        except Exception:
            pass   # the parser process tries again, and falls back to the other format
        try:
            fut = pool.submit(ingest_one, s, str(charges), str(raw), keep_raw, run_cms_validate)
            fut.add_done_callback(lambda f: finished.put((metro, f)))
        except Exception as e:
            finished.put((metro, {"file_id": file_id(s["mrf_url"]), "seconds": 0.0, "error": f"submit failed: {e}"}))

    with ProcessPoolExecutor(max_workers=workers) as pool, ThreadPoolExecutor(max_workers=DOWNLOAD_THREADS) as fetcher:
        for job in jobs:
            fetcher.submit(fetch, job)
        for i in range(1, len(jobs) + 1):
            metro, fut = finished.get()
            ahead.release()
            if isinstance(fut, dict):
                m = fut
            else:
                try:
                    m = fut.result()
                except Exception as e:
                    m = {"file_id": "?", "seconds": 0.0, "error": f"worker crashed: {e}"}
            status = f"ERROR {m['error'][:120]}" if m["error"] else (
                f"{m['format']:<4} {m['rows']:>11,} rows  {m['download_bytes'] / 1e6:>8.1f} MB -> "
                f"{m['parquet_bytes'] / 1e6:>7.1f} MB")
            print(f"  [{i:>3}/{len(jobs)}] {metro.id[:6]} {m['file_id']} {m['seconds']:>6.1f}s  {status}", flush=True)
    print(f"ingest: done in {time.time() - t0:,.0f}s")
    for metro in metros:
        print(f"\n{metro.id}:")
        summarize(paths.STAGED / metro.id / "charges")


def summarize(charges: Path) -> None:
    metas = [json.loads(p.read_text()) for p in charges.glob("*.meta.json")]
    ok = [m for m in metas if not m["error"]]
    print(f"\n{len(ok)}/{len(metas)} files parsed, {sum(m['rows'] for m in ok):,} rows, "
          f"{sum(m['payload_bytes'] for m in ok) / 1e9:.1f} GB raw -> {sum(m['parquet_bytes'] for m in ok) / 1e9:.2f} GB Parquet")
    for m in metas:
        if m["error"]:
            print(f"  failed {m['file_id']}: {m['error'][:150]}  ({m['mrf_url'][:90]})")
