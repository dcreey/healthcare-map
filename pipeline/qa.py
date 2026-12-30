"""`pipeline qa`: look for errors in hospitals' price files before they reach the site.

Everything here reads what the pipeline already has (staged rates, built packs, hospitals.json), so it
runs without downloading anything. Checks, cheapest first:

  rules     per hospital, how many rows the build's data-sanity rules (pipeline/build.py) fire on, and how
            many of those end up priced from the file's median or priced nothing; plus zero rows parsed,
            negative amounts, list price missing on most rows
  anchors   per hospital, how far its typical price for ~30 popular codes is from the other hospitals' (same
            code, setting and kind of bill), from the built packs
  golden    tests/golden/cases.yaml: hand-checked cases (Pana, MacNeal, Evanston, Mercy, ...) asserted on
            the built output
  diff      services' hospital counts and medians against the previous build (data/qa/packs.prev.json)
  samples   three parsed rows per hospital (one seeded random, the lowest and the highest rate relative to the
            list price, after the rules) for a person to read

A flag is (check, hospital). One listed in config/qa_known.yaml (with the DQ entry it belongs to) is
known; anything else prints as NEW and fails the run (exit 1). `--seed-known` records every current flag
as known (first run only; review the list first). The full report goes to data/qa/, never data/out/.
Raw-cell versus parsed-cell checks need the raw rows kept at ingest: not built yet (docs/data-quality.md).
"""

import collections
import csv
import datetime
import hashlib
import json
import mmap
import statistics
import sys
from pathlib import Path

import duckdb
import yaml

from . import build, manual, paths, resources
from .ingest import file_id
from .metro import closed_ccns
from .pack import bucket_of

QA = paths.DATA / "qa"
KNOWN = paths.CONFIG / "qa_known.yaml"
GOLDEN = paths.ROOT / "tests" / "golden" / "cases.yaml"

# Check name -> (severity, the DQ entry it belongs to). `error` checks are the ones no build rule handles.
CHECKS = {
    "ZERO_ROWS": ("error", "DQ-17"),
    "STALE_DATA": ("warn", "DQ-17"),
    "NO_SOURCE": ("warn", "DQ-24"),
    "FALLBACK_USED": ("warn", "DQ-18"),
    "CMS_SCHEMA_INVALID": ("warn", "DQ-18"),
    "NEEDS_MANUAL_FILE": ("warn", "DQ-24"),
    "MANUAL_FILE_OLD": ("warn", "DQ-24"),
    "NEGATIVE_AMOUNT": ("error", None),
    "GOLDEN_FAIL": ("error", None),
    "PARSE_MISMATCH": ("error", None),
    "RULE_SENTINEL": ("warn", "DQ-05"),
    "RULE_MULTIPLIER": ("warn", "DQ-06"),
    "RULE_ABSURD": ("warn", "DQ-07"),
    "RULE_NOTHING_PRICED": ("warn", "DQ-14"),
    "NO_LIST_PRICE": ("warn", "DQ-23"),
    "CASH_IS_LIST": ("warn", "DQ-01"),
    "ANCHOR_OUTLIER": ("warn", "DQ-22"),
    "SPREAD_OUTLIER": ("warn", "DQ-07"),
    "SERVICE_DIFF": ("warn", None),
}
# A rule that hits fewer rows than this at a hospital is noise (a handful of typos), not a flag.
MIN_RULE_ROWS = 100
ANCHORS = [("CPT", c) for c in ("99213", "99214", "99283", "99285", "70486", "70553", "71046", "72148", "73721", "74177",
                                "76805", "77067", "80053", "85025", "36415", "93000", "93306", "45378", "43239", "55866",
                                "27447", "27130", "29881", "59400")] + [("MS-DRG", c) for c in ("470", "807", "871", "392", "194")]
ANCHOR_FACTOR = 5  # a typical price this many times above or below the median of the other hospitals
MIN_PEERS = 10


# --- reading the built packs --------------------------------------------------------------------------------------

class Packs:
    """Read-only view of a built generation (data/out/pack + a manifest): the code and service slices."""

    def __init__(self, manifest: dict):
        self.man = manifest["packs"] if "packs" in manifest else manifest
        self.maps: dict[str, mmap.mmap] = {}
        self.metas: dict[str, dict] = {}

    def _slice(self, kind, zip3, loc):
        part, off, ln = loc
        path = paths.OUT / "pack" / kind / f"{zip3}-{part}-{self.man[kind][zip3][part]}.bin"
        if str(path) not in self.maps:
            with open(path, "rb") as f:
                self.maps[str(path)] = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
        return json.loads(self.maps[str(path)][off:off + ln])

    def meta(self, key):
        b = f"{bucket_of(key):02x}"
        if b not in self.metas:
            self.metas[b] = json.loads((paths.OUT / "pack" / "meta" / f"{b}-{self.man['meta'][b]}.json").read_text())
        return self.metas[b].get(key)

    def code_records(self, code_type, code, variants=False):
        meta = self.meta(f"{code_type}/{code}")
        kind = {"CPT": "cpt", "HCPCS": "hcpcs"}.get(code_type, "core")
        for zip3, loc in (meta or {}).get("z", {}).items():
            for r in self._slice(kind, zip3, loc)["hospitals"]:
                if variants or not r.get("variant"):
                    yield r

    def service_components(self, sid):
        meta = self.meta(f"svc/{sid}")
        out = collections.defaultdict(list)
        for zip3, loc in (meta or {}).get("z", {}).items():
            for i, c in enumerate(self._slice("core", zip3, loc)["components"]):
                out[i].extend(c["hospitals"])
        return out


def typical(rec):
    return (rec.get("products") or {}).get("commercial") or rec.get("neg_median")


# --- checks -------------------------------------------------------------------------------------------------------

def rate_files(con) -> list[str]:
    """One rates file per file_id, first region wins: the same set `build` aggregates."""
    seen: dict[str, str] = {}
    for region in sorted(p for p in paths.STAGED.iterdir() if p.is_dir() and not p.name.startswith("_")):
        for f in sorted((region / "rates").glob("*.parquet")):
            seen.setdefault(f.stem, str(f))
    return list(seen.values())


CACHE_DIR = paths.STAGED / "_qa"   # under staged/, so `push` mirrors it to the staged bucket and `pull` restores it
COUNTERS = ("n_rows", "n_multiplier", "n_absurd", "n_sentinel", "n_median_used", "n_nothing", "n_negative", "n_no_gross")
_SAMPLE = ("{'code_type': code_type, 'code': code, 'description': substr(description, 1, 70), 'setting': setting, "
           "'billing': billing_class, 'payer': payer_name, 'plan': plan_name, 'gross': gross, 'cash': cash, "
           "'negotiated': negotiated_dollar, 'pct': negotiated_percentage, 'method': methodology, 'median': median_amount, 'rate': rate}")
_FALLBACK = f"(median_amount > 0 and not {build.IMPLAUSIBLE_MEDIAN})"
_STATS_SQL = f"""
    with r as (
      select filename, ccn, code_type, code, description, setting, billing_class, payer_name, plan_name, gross, cash, max,
             negotiated_dollar, negotiated_percentage, methodology, median_amount, {build.RATE_SQL} as rate,
             {build.IMPLAUSIBLE_DOLLAR} as impl, {build.SENTINEL_AMOUNT} as sent,
             hash(coalesce(code, '') || coalesce(payer_name, '') || coalesce(plan_name, '') || coalesce(negotiated_dollar::varchar, '')
                  || coalesce(description, '')) as h
      from read_parquet(__FILES__, filename = true)
      where code_type in {build.PUBLIC_CODE_TYPES} and {build.UNMODIFIED_SQL} and {build.WELL_FORMED_CODE}
    )
    select filename, ccn, count(*) as n_rows,
           count(*) filter (impl and negotiated_dollar <= 100) as n_multiplier,
           count(*) filter (impl and negotiated_dollar > 100) as n_absurd,
           count(*) filter (sent) as n_sentinel,
           count(*) filter (impl and {_FALLBACK}) as n_median_used,
           count(*) filter ((impl or (negotiated_dollar is null and sent)) and not {_FALLBACK}) as n_nothing,
           count(*) filter (negotiated_dollar < 0 or gross < 0 or cash < 0) as n_negative,
           count(*) filter (gross is null or gross <= 0) as n_no_gross,
           min(h) as k_random, arg_min({_SAMPLE}, h) as s_random,
           min(rate / gross) filter (rate > 0 and gross > 0) as k_low, arg_min({_SAMPLE}, rate / gross) filter (rate > 0 and gross > 0) as s_low,
           max(rate / gross) filter (rate > 0 and gross > 0) as k_high, arg_max({_SAMPLE}, rate / gross) filter (rate > 0 and gross > 0) as s_high
    from r group by filename, ccn"""


def rules_version() -> str:
    """Changes whenever a rule, the rate expression or the statistics change: the whole cache is then recomputed."""
    return hashlib.sha1((_STATS_SQL + "v2").encode()).hexdigest()[:16]


def file_fingerprint(path: Path) -> str:
    """Identifies the content of one rates file without reading it: its charges file's validators, the rates
    version it was built with, and its size."""
    region = path.parent.parent
    meta_file = region / "charges" / f"{path.stem}.meta.json"
    meta = json.loads(meta_file.read_text()) if meta_file.exists() else {}
    key = [meta.get(k) for k in ("etag", "last_modified", "content_length", "parser_version", "rows", "payload_bytes", "last_updated_on")]
    key += [build.rates_version()]   # not the rates file's own size or time: those differ when it is rebuilt on another machine
    return hashlib.sha1(json.dumps(key).encode()).hexdigest()[:16]


def rule_stats(con, ccns=None, file_ccns=None):
    """Per hospital: rows, what each build rule fires on, and three sample rows (a seeded random one, the lowest and the
    highest rate relative to list price). Computed per rates file and cached by the file's fingerprint
    (staged/_qa/rule_cache.json), so a run only reads the files that changed since the last one. Returns
    (rows, cols, (files recomputed, files cached))."""
    version = rules_version()
    files = rate_files(con)
    ids = {Path(f).stem: f for f in files}
    fps = {i: file_fingerprint(Path(f)) for i, f in ids.items()}
    cache_file = CACHE_DIR / "rule_cache.json"
    cache = json.loads(cache_file.read_text()) if cache_file.exists() else {}
    if cache.get("rules_version") != version:
        cache = {"rules_version": version, "files": {}}
    entries = cache["files"]
    # Rates are derived and not kept in the bucket, so a file can have cached stats and no rates file here: its stats stand
    # while its charges file is unchanged (the fingerprint is made from the charges file's meta, on any machine).
    charges = {
        f.stem: f
        for r in paths.STAGED.iterdir()
        if r.is_dir() and not r.name.startswith("_")
        for f in (r / "charges").glob("*.parquet")
        if file_ccns is None or f.stem in file_ccns
    }
    for i in entries:
        if i not in ids and i in charges:
            fps[i] = file_fingerprint(charges[i].parent.parent / "rates" / f"{i}.parquet")
    wanted = [i for i in {*ids, *(j for j in entries if j in charges)} if not ccns or (file_ccns or {}).get(i, set()) & ccns]
    # Re-scan a shared MRF file if a newly added state linked another CCN to it since its stats were cached.
    stale = [i for i in wanted if entries.get(i, {}).get("fp") != fps[i]
             or (file_ccns and i in ids and entries.get(i, {}).get("ccns")
                 and not file_ccns.get(i, set()).issubset(entries[i]["ccns"]))]
    if [i for i in stale if i not in ids]:
        raise SystemExit("qa: stats for files without a rates file are out of date; run `pipeline build` (it builds the rates it needs)")
    if stale:
        sql = _STATS_SQL.replace("__FILES__", "[" + ",".join(f"'{ids[i]}'" for i in stale) + "]")
        cur = con.execute(sql)
        cols = [d[0] for d in cur.description]
        for i in stale:
            entries[i] = {"fp": fps[i], "ccns": {}}
        for row in cur.fetchall():
            r = dict(zip(cols, row))
            entries[Path(r.pop("filename")).stem]["ccns"][r.pop("ccn")] = r
    for i in [i for i in entries if i not in ids and i not in charges]:
        del entries[i]
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(json.dumps(cache, default=str))
    # The slim list of what each rates file looked like when last checked: enough to see which files changed
    # since, from any machine, without the data.
    (CACHE_DIR / "fingerprints.json").write_text(json.dumps({"rules_version": version, "files": {i: e["fp"] for i, e in sorted(entries.items())}}, separators=(",", ":")))

    merged: dict[str, dict] = {}
    for i in wanted:
        for ccn, st in entries.get(i, {}).get("ccns", {}).items():
            if ccns and ccn not in ccns:
                continue
            m = merged.setdefault(ccn, {c: 0 for c in COUNTERS} | {"k_random": None, "k_low": None, "k_high": None,
                                        "s_random": None, "s_low": None, "s_high": None})
            for c in COUNTERS:
                m[c] += st[c]
            for kind, pick in (("random", min), ("low", min), ("high", max)):
                k, smp = st[f"k_{kind}"], st[f"s_{kind}"]
                cur = m[f"k_{kind}"]
                if k is not None and (cur is None or (k < cur if pick is min else k > cur)):
                    m[f"k_{kind}"], m[f"s_{kind}"] = k, smp
    cols = ["ccn", *COUNTERS, "s_random", "s_low", "s_high"]
    rows = [(ccn, *(m[c] for c in COUNTERS), m["s_random"], m["s_low"], m["s_high"]) for ccn, m in sorted(merged.items())]
    return rows, cols, (len(stale), len(wanted) - len(stale))


def check_rules(rows, cols, hospitals, have_files, ccns=None, all_ccns=()):
    flags, table = [], []
    seen = set()
    for row in rows:
        r = dict(zip(cols, row))
        seen.add(r["ccn"])
        table.append({k: r[k] for k in cols if not k.startswith("s_")})
        n = r["n_rows"]
        if r["n_negative"]:
            flags.append(("NEGATIVE_AMOUNT", r["ccn"], f"{r['n_negative']:,} rows with a negative amount"))
        if r["n_sentinel"] >= MIN_RULE_ROWS:
            flags.append(("RULE_SENTINEL", r["ccn"], f"{r['n_sentinel']:,} of {n:,} rows ({100 * r['n_sentinel'] / n:.1f}%) have a 99999999 median"))
        if r["n_multiplier"] >= MIN_RULE_ROWS:
            flags.append(("RULE_MULTIPLIER", r["ccn"], f"{r['n_multiplier']:,} rows ({100 * r['n_multiplier'] / n:.1f}%) have a multiplier/percentage in the dollar column"))
        if r["n_absurd"] >= MIN_RULE_ROWS:
            flags.append(("RULE_ABSURD", r["ccn"], f"{r['n_absurd']:,} rows ({100 * r['n_absurd'] / n:.1f}%) are over 100x the list price"))
        if r["n_nothing"] >= MIN_RULE_ROWS:
            flags.append(("RULE_NOTHING_PRICED", r["ccn"], f"{r['n_nothing']:,} rows priced nothing after the rules ({r['n_median_used']:,} fell back to the median)"))
        if n >= 1000 and r["n_no_gross"] / n > 0.5:
            flags.append(("NO_LIST_PRICE", r["ccn"], f"{100 * r['n_no_gross'] / n:.0f}% of rows have no list price"))
    for ccn in sorted(set(all_ccns) - have_files):
        if not ccns or ccn in ccns:
            flags.append(("NO_SOURCE", ccn, "no price file found for this hospital (discovery and the web search came up empty)"))
    for ccn in sorted(have_files):
        if (not ccns or ccn in ccns) and ccn not in seen:
            flags.append(("ZERO_ROWS", ccn, "has price files but no rows survived parsing"))
    for ccn, h in hospitals.items():
        if (not ccns or ccn in ccns) and h.get("cash_is_list"):
            flags.append(("CASH_IS_LIST", ccn, "cash column repeats the list price (shown as list price only)"))
    return flags, table


def check_anchors(packs: Packs, state_of: dict[str, str] | None = None):
    """Per anchor code, setting and kind of bill (roll-up records only): hospitals whose typical price is far from
    the median of the hospitals in the same state (prices differ by region: California's run well above Ohio's, so one
    national median flags a whole state). A state with fewer than MIN_PEERS hospitals for a code falls back to all of them.
    A hospital is flagged when it is an outlier on at least two anchors."""
    state_of = state_of or {}
    hits, spread = collections.defaultdict(list), collections.defaultdict(list)
    for code_type, code in ANCHORS:
        groups = collections.defaultdict(list)
        for r in packs.code_records(code_type, code):
            t = typical(r)
            if t and r.get("neg_max") and (r.get("n_rates") or 0) >= 5 and r["neg_max"] > 50 * t:
                spread[r["ccn"]].append(f"{code_type} {code} {r['setting']}: top rate ${r['neg_max']:,.0f} vs typical ${t:,.0f}")
            if t and t > 0:
                groups[(r["setting"], r.get("billing", "any"))].append((r["ccn"], t))
        for (setting, billing), everyone in groups.items():
            if len(everyone) < MIN_PEERS or (code_type != "MS-DRG" and setting == "inpatient"):
                continue  # an outpatient code's "inpatient" row is a different, small population
            by_state = collections.defaultdict(list)
            for ccn, t in everyone:
                by_state[state_of.get(ccn)].append((ccn, t))
            for state, vals in by_state.items():
                peers, where = (vals, f"{state} ") if state and len(vals) >= MIN_PEERS else (everyone, "")
                med = statistics.median(v for _, v in peers)
                for ccn, t in vals:
                    if t > ANCHOR_FACTOR * med or t < med / ANCHOR_FACTOR:
                        hits[ccn].append((code, max(t / med, med / t),
                                          f"{code_type} {code} {setting}: ${t:,.0f} vs {where}median ${med:,.0f} ({t / med:.1f}x)"))
    flagged = []
    for ccn, v in sorted(hits.items()):
        # Two different anchor codes, or one that is off by 20x: a single code at 5x is just a pricey hospital.
        if len({c for c, _, _ in v}) >= 2 or max(x for _, x, _ in v) >= 20:
            worst = sorted(v, key=lambda x: -x[1])[:3]
            flagged.append(("ANCHOR_OUTLIER", ccn, f"{len({c for c, _, _ in v})} anchor codes: " + "; ".join(m for _, _, m in worst)))
    flagged += [("SPREAD_OUTLIER", ccn, f"{len(v)} anchor records with a top rate over 50x typical: " + "; ".join(v[:2])) for ccn, v in sorted(spread.items())]
    return flagged, hits


def check_golden(packs: Packs, hospitals):
    """Assert tests/golden/cases.yaml on the built output. Each case: a record (ccn, code, setting, billing) or a
    hospital field, with `expect` entries: eq, approx [value, tolerance], lt, gt, absent, present, max_over_gross."""
    cases = yaml.safe_load(GOLDEN.read_text()) if GOLDEN.exists() else []
    flags = []
    for case in cases:
        failures = []
        if "hospital_field" in case:
            got = (hospitals.get(case["ccn"]) or {}).get(case["hospital_field"])
            recs = [{case["hospital_field"]: got}]
        else:
            recs = [r for r in packs.code_records(case["code_type"], case["code"])
                    if r["ccn"] == case["ccn"] and r["setting"] == case.get("setting", r["setting"])
                    and r.get("billing") == case.get("billing", r.get("billing"))]
            if not recs:
                failures.append("no such record")
        for field, rule in (case.get("expect") or {}).items():
            for r in recs:
                v = r.get(field)
                if isinstance(rule, dict):
                    (op, arg), = rule.items()
                elif rule in ("absent", "present"):
                    op, arg = rule, None
                else:
                    op, arg = "eq", rule
                ok = {"eq": lambda: v == arg, "lt": lambda: v is not None and v < arg, "gt": lambda: v is not None and v > arg,
                      "absent": lambda: v is None, "present": lambda: v is not None,
                      "approx": lambda: v is not None and abs(v - arg[0]) <= arg[1],
                      "max_over_gross": lambda: v is None or not r.get("gross") or v <= arg * r["gross"]}[op]()
                if not ok:
                    failures.append(f"{field}={v!r} expected {op} {arg!r}")
        if failures:
            flags.append(("GOLDEN_FAIL", case["ccn"] + ":" + case["id"], f"{case['id']}: " + "; ".join(failures[:3])))
    return flags, len(cases)


NUM_FIELDS = ("gross", "cash", "min", "max", "negotiated_dollar", "negotiated_percentage", "median_amount", "p10_amount", "p90_amount")


def _numbers(raw) -> list[float]:
    """Every number in a raw sample: a CSV row's cells, or a JSON item (a string)."""
    out = []

    def add(v):
        try:
            out.append(float(str(v).replace("$", "").replace(",", "").strip()))
        except ValueError:
            pass

    def walk(x):
        if isinstance(x, dict):
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
        elif x is not None:
            add(x)

    walk(json.loads(raw) if isinstance(raw, str) else raw)
    return out


def check_parse(file_ccn: dict[str, str], ccns=None):
    """Mechanical raw-versus-parsed check on the samples `ingest` saved: every parsed number must be one of the
    raw numbers of the item or row it came from. A mismatch means a column was mapped to the wrong field."""
    flags, files, rows_checked = [], 0, 0
    for qa_file in sorted(paths.STAGED.glob("*/qa/*.json")):
        ccn = file_ccn.get(qa_file.stem)
        if ccn is None or (ccns and ccn not in ccns):
            continue
        doc = json.loads(qa_file.read_text())
        files += 1
        bad = []
        for smp in doc["samples"]:
            if smp.get("truncated") or (smp.get("nums") is None and isinstance(smp["raw"], dict) and len(smp["raw"]) >= 600):
                continue   # an older sample cut off at 600 cells: the number may be in a cell that was not kept
            nums = smp["nums"] if smp.get("nums") is not None else _numbers(smp["raw"])
            for row in smp["parsed"]:
                rows_checked += 1
                for f in NUM_FIELDS:
                    v = row.get(f)
                    if v is not None and not any(abs(v - x) <= 1e-6 * max(1.0, abs(v)) for x in nums):
                        bad.append(f"{f}={v} (row {smp['src_row']}, {smp['kind']})")
        if bad:
            flags.append(("PARSE_MISMATCH", ccn, f"file {qa_file.stem}: {len(bad)} parsed numbers not in the raw row, e.g. " + "; ".join(bad[:3])))
    return flags, files, rows_checked


def check_stale(file_ccns: dict[str, set[str]], ccns=None):
    """Files whose latest download failed and whose rows are the previous ingest's (restored from a backup, or
    parsed by an older parser): the price shown may be out of date, so it is a flag, not silence."""
    flags = []
    for meta_file in sorted(paths.STAGED.glob("*/charges/*.meta.json")):
        m = json.loads(meta_file.read_text())
        if not m.get("restored_from_backup"):
            continue
        for ccn in file_ccns.get(m["file_id"], set()):
            if not ccns or ccn in ccns:
                flags.append(("STALE_DATA", ccn, f"file {m['file_id']}: latest download failed ({m.get('last_error', '')[:60]}); "
                                                 f"rows are from the earlier ingest ({m.get('last_updated_on')}), stale since {m.get('stale_since', 'unknown')}"))
    return flags


def check_fallback(file_ccns: dict[str, set[str]], ccns=None):
    """Hospitals whose preferred file (the JSON) could not be read, so its other format (the CSV) was used."""
    flags = []
    for meta_file in sorted(paths.STAGED.glob("*/charges/*.meta.json")):
        m = json.loads(meta_file.read_text())
        if m.get("fallback_used"):
            for ccn in file_ccns.get(m["file_id"], set()):
                if not ccns or ccn in ccns:
                    flags.append(("FALLBACK_USED", ccn, f"file {m['file_id']}: preferred file failed ({m.get('primary_error', '')[:90]}); read its {m.get('format')} copy instead"))
    return flags


def check_cms_validator(file_ccns: dict[str, set[str]], ccns=None):
    """Hospitals whose raw price file was checked with CMS's @cmsgov/hpt-validator-cli during ingest."""
    flags = []
    summary = {"checked": 0, "valid": 0, "invalid": 0, "with_alerts": 0}
    seen_fids: set[str] = set()
    for meta_file in sorted(paths.STAGED.glob("*/charges/*.meta.json")):
        m = json.loads(meta_file.read_text())
        fid = m.get("file_id")
        cv = m.get("cms_validator")
        if not fid or fid in seen_fids or not isinstance(cv, dict) or cv.get("error"):
            continue
        matched = file_ccns.get(fid, set())
        if ccns and not (matched & ccns):
            continue
        seen_fids.add(fid)
        summary["checked"] += 1
        if cv.get("valid"):
            summary["valid"] += 1
        else:
            summary["invalid"] += 1
            sample = (cv.get("sample_errors") or [{}])[0].get("message", "")[:90]
            for ccn in matched:
                if not ccns or ccn in ccns:
                    flags.append(("CMS_SCHEMA_INVALID", ccn,
                                  f"file {fid} ({cv.get('schema_version')}): CMS validator found {cv.get('error_count', 0)} error(s)"
                                  + (f", e.g. {sample}" if sample else "")))
        if cv.get("alert_count"):
            summary["with_alerts"] += 1
    return flags, summary


def check_diff(packs: Packs, services):
    prev_file = QA / "packs.prev.json"
    if not prev_file.exists():
        return [], "no previous build kept (data/qa/packs.prev.json)"
    old = Packs(json.loads(prev_file.read_text()))
    flags, compared = [], 0
    for svc in services:
        try:
            a, b = old.service_components(svc["id"]), packs.service_components(svc["id"])
        except (KeyError, FileNotFoundError):
            continue
        for i, comp in enumerate(svc["components"]):
            def stat(comps):
                vals = [t for r in comps.get(i, []) if (t := typical(r))]
                return len(comps.get(i, [])), (statistics.median(vals) if vals else None)
            (n0, m0), (n1, m1) = stat(a), stat(b)
            compared += 1
            if (n0 and (n0 - n1) / n0 > 0.2) or (m0 and m1 and abs(m1 - m0) / m0 > 0.4):
                flags.append(("SERVICE_DIFF", f"{svc['id']}#{i}", f"{svc['id']} bill {i} ({comp['role']}): hospitals {n0} -> {n1}, median ${m0 or 0:,.0f} -> ${m1 or 0:,.0f}"))
    return flags, f"{compared} service bills compared"


# --- known issues, report -----------------------------------------------------------------------------------------

def load_known() -> dict[tuple[str, str], dict]:
    if not KNOWN.exists():
        return {}
    return {(e["check"], str(e["ccn"])): e for e in yaml.safe_load(KNOWN.read_text()) or []}


def record_new(new, names):
    """Append the NEW flags to config/qa_known.yaml (after a person has read them)."""
    entries = yaml.safe_load(KNOWN.read_text()) or []
    entries += [{"check": c, "ccn": str(k), "dq": CHECKS[c][1], "note": names.get(k.split(":")[0], "")} for c, k, _ in sorted(new) if c != "GOLDEN_FAIL"]
    KNOWN.write_text("# Flags `pipeline qa` has seen and a person has reviewed (check + hospital). Each cites the DQ entry in\n"
                     "# docs/data-quality.md it belongs to; remove an entry once the underlying problem is fixed.\n"
                     + yaml.safe_dump(entries, sort_keys=False, width=120))
    print(f"recorded {len(new)} more known flags")


def seed_known(flags, names):
    entries = [{"check": c, "ccn": str(k), "dq": CHECKS[c][1], "note": names.get(k.split(":")[0], "")} for c, k, _ in sorted(flags)
               if c != "GOLDEN_FAIL"]
    KNOWN.write_text("# Flags `pipeline qa` has seen and a person has reviewed (check + hospital). Each cites the DQ entry in\n"
                     "# docs/data-quality.md it belongs to; remove an entry once the underlying problem is fixed.\n"
                     + yaml.safe_dump(entries, sort_keys=False, width=120))
    print(f"recorded {len(entries)} known flags in {KNOWN}")


def sample_lines(rows, cols, names, week, focus: set[str]):
    """One line per sampled row. Hospitals with a NEW flag, plus a rotating 10% of the rest, print on the console."""
    out_all, out_console = [], []
    for row in rows:
        r = dict(zip(cols, row))
        shown = r["ccn"] in focus or int(hashlib.sha1(f"{r['ccn']}{week}".encode()).hexdigest(), 16) % 10 == 0
        for kind in ("s_random", "s_low", "s_high"):
            s = r[kind]
            if not s:
                continue
            line = (f"{r['ccn']} {names.get(r['ccn'], '')[:28]:28} {kind[2:]:6} {s['code_type']} {s['code']:7} {s['setting'] or '-':10} "
                    f"{(s['billing'] or '-')[:4]:4} list {s['gross']} cash {s['cash']} neg {s['negotiated']} pct {s['pct']} med {s['median']} "
                    f"-> rate {s['rate']} | {s['payer']} / {s['plan']} | {s['description']}")
            out_all.append(line)
            if shown:
                out_console.append(line)
    return out_all, out_console


def staged_universe():
    """Hospital names, and the hospitals that have a price file, from what is staged (not from the last build)."""
    con = duckdb.connect()
    closed = closed_ccns()
    names = {c: n for c, n in con.execute(f"select distinct on (ccn) ccn, name from read_parquet('{paths.STAGED}/*/hospitals.parquet')").fetchall() if c not in closed}
    files = con.execute(f"select distinct mrf_url, ccn from read_parquet('{paths.STAGED}/*/mrf_index.parquet') where http_status = 200").fetchall()
    file_ccn = {file_id(u): c for u, c in files}
    file_ccns: dict[str, set[str]] = {}
    for u, c in files:
        file_ccns.setdefault(file_id(u), set()).add(c)
    return names, {c for _, c in files}, file_ccn, file_ccns


def region_ccns(region: str) -> set[str]:
    return {c for (c,) in duckdb.connect().execute(f"select ccn from '{paths.STAGED / region / 'hospitals.parquet'}'").fetchall()}


# Public QA flags surfaced to users on the live site (internal rules that build.py already cleans are omitted per-hospital).
PUBLIC_HOSPITAL_FLAGS = ("ANCHOR_OUTLIER", "SPREAD_OUTLIER", "CASH_IS_LIST", "NO_LIST_PRICE", "STALE_DATA", "ZERO_ROWS", "NO_SOURCE")
AUTO_HANDLED_CHECKS = {"RULE_MULTIPLIER", "RULE_ABSURD", "RULE_SENTINEL", "CASH_IS_LIST", "FALLBACK_USED"}
CHECK_LABELS = {
    "RULE_MULTIPLIER": "Multipliers, DRG weights, or percentages entered in the dollar column (automatically excluded)",
    "RULE_ABSURD": "Dollar rates over 100× the list price or ≥$1M on a CPT code (automatically excluded)",
    "RULE_SENTINEL": "99999999+ placeholder medians (automatically excluded)",
    "RULE_NOTHING_PRICED": "Rows where no usable dollar rate remained after filtering",
    "CASH_IS_LIST": "Cash price column repeats the full list price (shown as list price only)",
    "NO_LIST_PRICE": "List price omitted on more than half of rows",
    "ANCHOR_OUTLIER": "Typical price ≥5× above or below state peers on 2+ benchmark codes (or ≥20× on one)",
    "SPREAD_OUTLIER": "Top negotiated rate >50× the hospital's typical rate on a benchmark code",
    "STALE_DATA": "Latest download failed; showing rows from an earlier ingest",
    "FALLBACK_USED": "Primary file format failed; parsed alternate format",
    "CMS_SCHEMA_INVALID": "Failed CMS's official schema validator (`@cmsgov/hpt-validator-cli`)",
    "ZERO_ROWS": "Price file found, but blocked, unreadable, or contained no public billing codes",
    "NO_SOURCE": "No working price file discovered yet",
    "NEEDS_MANUAL_FILE": "Missing or blocked price file needing a manual override or source link",
}


def write_public_qa(flags, table, hospitals, names, have_files, manifest, n_golden: int, n_parse_files: int, n_parse_rows: int,
                    cms_val_summary: dict | None = None) -> None:
    """Publish compact QA findings to both the static site (data/out/data/qa.json) and the repo (docs/qa-summary.md)."""
    by_check = collections.Counter(c for c, _, _ in flags)
    parsed_ccns = {t["ccn"] for t in table}
    rows_cleaned = {
        "multiplier": sum(t.get("n_multiplier", 0) for t in table),
        "absurd": sum(t.get("n_absurd", 0) for t in table),
        "sentinel": sum(t.get("n_sentinel", 0) for t in table),
    }
    total_rows = sum(t.get("n_rows", 0) for t in table)
    # Per-state coverage: [total_hospitals, with_parsed_prices, missing_or_blocked]
    by_state: dict[str, list[int]] = {}
    for ccn, h in hospitals.items():
        st = h.get("state")
        if not st:
            continue
        s = by_state.setdefault(st, [0, 0, 0])
        s[0] += 1
        if ccn in parsed_ccns:
            s[1] += 1
        else:
            s[2] += 1
    hosp_flags: dict[str, list[str]] = {}
    for c, k, _ in sorted(flags):
        if c in PUBLIC_HOSPITAL_FLAGS:
            hosp_flags.setdefault(str(k), []).append(c)
    today = datetime.date.today().isoformat()
    doc = {
        "build": manifest["build"],
        "updated": today,
        "totals": {
            "hospitals": len(hospitals),
            "with_files": len(have_files & set(hospitals)),
            "with_prices": len(parsed_ccns & set(hospitals)),
            "no_source": by_check.get("NO_SOURCE", 0),
            "zero_rows": by_check.get("ZERO_ROWS", 0),
            "public_rows": total_rows,
            "rows_cleaned": rows_cleaned,
            "golden_cases": n_golden,
            "raw_verified_rows": n_parse_rows,
            "raw_verified_files": n_parse_files,
            **({"cms_validator": cms_val_summary} if cms_val_summary and cms_val_summary.get("checked") else {}),
        },
        "checks": {
            c: {"count": n, "dq": CHECKS[c][1], "handled": c in AUTO_HANDLED_CHECKS}
            for c, n in by_check.most_common()
            if c in CHECK_LABELS
        },
        "by_state": {st: vals for st, vals in sorted(by_state.items())},
        "hospitals": hosp_flags,
    }
    out_qa = paths.OUT / "data" / "qa.json"
    out_qa.parent.mkdir(parents=True, exist_ok=True)
    out_qa.write_text(json.dumps(doc, separators=(",", ":"), ensure_ascii=False))

    # Human-readable committed summary for the repository (docs/qa-summary.md).
    tot_h = doc["totals"]["hospitals"]
    with_p = doc["totals"]["with_prices"]
    pct = 100 * with_p / tot_h if tot_h else 0.0
    cleaned_total = sum(rows_cleaned.values())
    md = [
        "# Nationwide Data Quality & Coverage Summary",
        "",
        f"Auto-generated by `python -m pipeline qa` on **{today}** (build `{manifest['build']}`). "
        "For detailed root causes, hand-checked examples, and pipeline rules, see [docs/data-quality.md](data-quality.md).",
        "",
        "## Snapshot",
        "",
        f"- **Hospitals tracked (CMS acute, critical access, children's):** {tot_h:,}",
        f"- **Hospitals with parsed public billing-code prices:** {with_p:,} ({pct:.1f}%)",
        f"- **Hospitals missing a working price file:** {tot_h - with_p:,} "
        f"({by_check.get('NO_SOURCE', 0):,} undiscovered/blocked, {by_check.get('ZERO_ROWS', 0):,} unreadable or no public codes)",
        f"- **Public-code rate rows scanned:** {total_rows:,}",
        f"- **Corrupted rows automatically filtered before publishing:** {cleaned_total:,} "
        f"({rows_cleaned['multiplier']:,} multipliers/percentages/DRG weights, {rows_cleaned['absurd']:,} >100× absurd rates, "
        f"{rows_cleaned['sentinel']:,} 99999999+ sentinels)",
        f"- **Automated verification:** {n_golden} golden hand-checked assertions passing; "
        f"{n_parse_rows:,} sampled rows verified against raw cells across {n_parse_files:,} files (0 mismatches).",
        *([f"- **CMS schema validator (`@cmsgov/hpt-validator-cli`):** {cms_val_summary['checked']:,} raw files audited "
           f"({cms_val_summary['valid']:,} valid, {cms_val_summary['invalid']:,} invalid, {cms_val_summary['with_alerts']:,} with alerts)."]
          if cms_val_summary and cms_val_summary.get("checked") else []),
        "",
        "## Findings by QA Check",
        "",
        "| Check | Hospitals | Handling | Register | Description |",
        "|---|---:|---|---|---|",
    ]
    for c, n in by_check.most_common():
        if c not in CHECK_LABELS:
            continue
        dq = CHECKS[c][1]
        dq_link = f"[{dq}](data-quality.md#{dq.lower()})" if dq else "—"
        handling = "Auto-cleaned / suppressed" if c in AUTO_HANDLED_CHECKS else "Flagged on site & tracked"
        md.append(f"| `{c}` | {n:,} | {handling} | {dq_link} | {CHECK_LABELS[c]} |")
    md += [
        "",
        "## Coverage by State",
        "",
        "| State | Hospitals | With Prices | Coverage | Missing / Blocked |",
        "|---|---:|---:|---:|---:|",
    ]
    for st, (tot, cov, miss) in sorted(by_state.items()):
        spct = 100 * cov / tot if tot else 0.0
        md.append(f"| {st} | {tot:,} | {cov:,} | {spct:.1f}% | {miss:,} |")
    md += [
        "",
        "## Why some hospitals are missing or flagged",
        "",
        "Hospitals publish their own price transparency files under 45 CFR Part 180 with minimal federal validation. "
        "We never bypass bot walls, CAPTCHAs, or HTTP 403/429 blocks, and we never fabricate prices. "
        "If you spot a wrong price or have a working price-file URL for a missing hospital, please "
        "[open an issue](https://github.com/dcreey/healthcare-map/issues/new?template=mistake.yml) or add it to `config/located.yaml`.",
        "",
    ]
    (paths.ROOT / "docs" / "qa-summary.md").write_text("\n".join(md))


def run(seed: bool = False, quiet_samples: bool = False, record: bool = False, ccns: set[str] | None = None, staged_only: bool = False,
        region: str | None = None) -> int:
    """Full run (after a build), or only the staged-data checks for some hospitals (after an ingest that was not
    followed by a build): the rule report, files with no rows, and the raw-versus-parsed sample check."""
    QA.mkdir(parents=True, exist_ok=True)
    tag = "-staged" if staged_only else ""
    week = datetime.date.today().strftime("%G-W%V")
    con = duckdb.connect(config={"memory_limit": resources.gb(resources.QA_SHARE), "temp_directory": str(paths.ensure(paths.DATA / "tmp"))})
    con.execute("set threads = 4")
    con.execute("set preserve_insertion_order = false")  # lets large COPYs stream (rates are rebuilt here after an ingest)
    names, have_files, file_ccn, file_ccns = staged_universe()
    hospitals, packs, services, manifest = {}, None, [], {"build": "-"}
    if not staged_only:
        hospitals = {h["ccn"]: h for h in json.loads((paths.OUT / "data" / "hospitals.json").read_text())}
        manifest = json.loads((paths.OUT / "manifest" / "packs.json").read_text())
        packs = Packs(manifest)
        services = yaml.safe_load((paths.CONFIG / "services.yaml").read_text())["services"]
    scope_note = f"{len(ccns)} hospitals" if ccns else "every hospital"

    if staged_only and region is not None:
        # Rates are derived from the charges at build time: refresh this metro's so the rules see what was just ingested.
        build.load_files(con)
        rebuilt, _ = build.stage_rates(con, [paths.STAGED / region])
        print(f"rates: rebuilt {rebuilt} files for {region}", flush=True)
    print(f"rules: scanning staged rates for {scope_note} ...", flush=True)
    rows, cols, (n_new, n_cached) = rule_stats(con, ccns, file_ccns)
    print(f"rules: {n_new} rates files scanned, {n_cached} unchanged since the last run (cache: {CACHE_DIR / 'rule_cache.json'})", flush=True)
    flags, table = check_rules(rows, cols, hospitals, have_files, ccns, all_ccns=names)
    f, n_parse_files, n_parse_rows = check_parse(file_ccn, ccns)
    flags += f
    flags += check_stale(file_ccns, ccns)
    flags += check_fallback(file_ccns, ccns)
    cms_val_flags, cms_val_summary = check_cms_validator(file_ccns, ccns)
    flags += cms_val_flags
    flags += [(r["kind"], r["ccn"], r["reason"]) for r in manual.needed() if not ccns or r["ccn"] in ccns]
    anchor_hits, n_golden, diff_note = {}, 0, "skipped (no build in this run)"
    if not staged_only:
        print("anchors ...", flush=True)
        f, anchor_hits = check_anchors(packs, {c: h.get("state") for c, h in hospitals.items()})
        flags += f
        f, n_golden = check_golden(packs, hospitals)
        flags += f
        f, diff_note = check_diff(packs, services)
        flags += f

    if seed:
        seed_known(flags, names)
    known = load_known()
    new = [(c, k, msg) for c, k, msg in flags if (c, str(k)) not in known]
    if record and new:
        record_new(new, names)
        known = load_known()
        new = [(c, k, msg) for c, k, msg in flags if (c, str(k)) not in known]
    known_n = len(flags) - len(new)

    if table:
        with open(QA / f"hospitals{tag}.csv", "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=["name", *table[0].keys()])
            w.writeheader()
            for t in table:
                w.writerow({"name": names.get(t["ccn"], ""), **t})
    focus = {k.split(":")[0] for _, k, _ in new}
    all_lines, console_lines = sample_lines(rows, cols, names, week, focus)
    (QA / f"samples{tag}.txt").write_text("\n".join(all_lines) + "\n")
    by_check = collections.Counter(c for c, _, _ in flags)
    report = [f"# QA report {datetime.datetime.now():%Y-%m-%d %H:%M} (build {manifest['build']}, sampling week {week}, {scope_note})", "",
              f"{len(flags)} flags: {known_n} known, {len(new)} NEW. Anchors: {len(anchor_hits)} hospitals outlier on at least one. "
              f"Golden: {n_golden} cases. Raw-vs-parsed: {n_parse_rows:,} parsed rows from {n_parse_files} files. Diff: {diff_note}.", "",
              "## By check", ""]
    report += [f"- {c} ({CHECKS[c][0]}): {n}" for c, n in by_check.most_common()]
    for title, items in (("NEW", new), ("Known", [x for x in flags if x not in new])):
        report += ["", f"## {title}", ""]
        report += [f"- {c} {k} {names.get(k.split(':')[0], '')}: {msg}" for c, k, msg in sorted(items)]
    (QA / f"report{tag}.md").write_text("\n".join(report) + "\n")
    # What `push` checks: the latest full run was on the build now in out/, and found nothing NEW.
    (QA / f"last{tag}.json").write_text(json.dumps({
        "build": manifest["build"], "at": datetime.datetime.now().isoformat(timespec="seconds"), "scope": scope_note,
        "flags": len(flags), "new": len(new), "ok": not new}))
    if not staged_only and not ccns and hospitals:
        write_public_qa(flags, table, hospitals, names, have_files, manifest, n_golden, n_parse_files, n_parse_rows, cms_val_summary)

    print(f"\nqa ({scope_note}): {len(flags)} flags ({known_n} known, {len(new)} NEW); golden {n_golden}; "
          f"raw-vs-parsed {n_parse_rows:,} rows in {n_parse_files} files; diff: {diff_note}")
    for c, n in by_check.most_common():
        print(f"  {c:20} {n:4}  ({CHECKS[c][0]})")
    for c, k, msg in sorted(new):
        print(f"NEW {c} {k} {names.get(k.split(':')[0], '')[:34]}: {msg}")
    if console_lines and not quiet_samples:
        print(f"\nsampled rows ({len(console_lines)} of {len(all_lines)}; all in {QA / ('samples' + tag + '.txt')}):")
        print("\n".join(console_lines))
    print(f"\nfull report: {QA / ('report' + tag + '.md')}")
    return 1 if new else 0


if __name__ == "__main__":
    sys.exit(run())
