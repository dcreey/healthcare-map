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

from . import build, paths
from .ingest import file_id
from .pack import bucket_of

QA = paths.DATA / "qa"
KNOWN = paths.CONFIG / "qa_known.yaml"
GOLDEN = paths.ROOT / "tests" / "golden" / "cases.yaml"

# Check name -> (severity, the DQ entry it belongs to). `error` checks are the ones no build rule handles.
CHECKS = {
    "ZERO_ROWS": ("error", "DQ-17"),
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
    for region in sorted(p for p in paths.STAGED.iterdir() if p.is_dir() and p.name != "_national"):
        for f in sorted((region / "rates").glob("*.parquet")):
            seen.setdefault(f.stem, str(f))
    return list(seen.values())


def rule_stats(con, week: str, ccns=None):
    """One scan of every staged rate: per hospital, rows, what each build rule fires on, and three sample rows."""
    files = "[" + ",".join(f"'{f}'" for f in rate_files(con)) + "]"
    impl, sent = build.IMPLAUSIBLE_DOLLAR, build.SENTINEL_AMOUNT
    scope = f"and ccn in ({','.join(repr(c) for c in ccns)})" if ccns else ""
    fallback = f"(median_amount > 0 and not {sent})"
    sample = ("{'code_type': code_type, 'code': code, 'description': substr(description, 1, 70), 'setting': setting, "
              "'billing': billing_class, 'payer': payer_name, 'plan': plan_name, 'gross': gross, 'cash': cash, "
              "'negotiated': negotiated_dollar, 'pct': negotiated_percentage, 'method': methodology, 'median': median_amount, 'rate': rate}")
    return con.execute(f"""
        with r as (
          select ccn, file_id, code_type, code, description, setting, billing_class, payer_name, plan_name, gross, cash,
                 negotiated_dollar, negotiated_percentage, methodology, median_amount, {build.RATE_SQL} as rate,
                 {impl} as impl, {sent} as sent
          from read_parquet({files})
          where code_type in {build.PUBLIC_CODE_TYPES} and (modifiers is null or modifiers = '') and {build.WELL_FORMED_CODE}
                {scope}
        )
        select ccn, count(*) as n_rows,
               count(*) filter (impl and negotiated_dollar < 10) as n_multiplier,
               count(*) filter (impl and negotiated_dollar >= 10) as n_absurd,
               count(*) filter (sent) as n_sentinel,
               count(*) filter (impl and {fallback}) as n_median_used,
               count(*) filter ((impl or (negotiated_dollar is null and sent)) and not {fallback}) as n_nothing,
               count(*) filter (negotiated_dollar < 0 or gross < 0 or cash < 0) as n_negative,
               count(*) filter (gross is null or gross <= 0) as n_no_gross,
               arg_min({sample}, hash(coalesce(code, '') || coalesce(payer_name, '') || coalesce(plan_name, '')
                                      || coalesce(negotiated_dollar::varchar, '') || coalesce(description, '') || '{week}')) as s_random,
               arg_min({sample}, rate / gross) filter (rate > 0 and gross > 0) as s_low,
               arg_max({sample}, rate / gross) filter (rate > 0 and gross > 0) as s_high
        from r group by ccn order by ccn""").fetchall(), [d[0] for d in con.description]


def check_rules(rows, cols, hospitals, have_files, ccns=None):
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
            flags.append(("RULE_MULTIPLIER", r["ccn"], f"{r['n_multiplier']:,} rows ({100 * r['n_multiplier'] / n:.1f}%) have a dollar under $10 on a list price over 20x"))
        if r["n_absurd"] >= MIN_RULE_ROWS:
            flags.append(("RULE_ABSURD", r["ccn"], f"{r['n_absurd']:,} rows ({100 * r['n_absurd'] / n:.1f}%) are over 100x the list price"))
        if r["n_nothing"] >= MIN_RULE_ROWS:
            flags.append(("RULE_NOTHING_PRICED", r["ccn"], f"{r['n_nothing']:,} rows priced nothing after the rules ({r['n_median_used']:,} fell back to the median)"))
        if n >= 1000 and r["n_no_gross"] / n > 0.5:
            flags.append(("NO_LIST_PRICE", r["ccn"], f"{100 * r['n_no_gross'] / n:.0f}% of rows have no list price"))
    for ccn in sorted(have_files):
        if (not ccns or ccn in ccns) and ccn not in seen:
            flags.append(("ZERO_ROWS", ccn, "has price files but no rows survived parsing"))
    for ccn, h in hospitals.items():
        if (not ccns or ccn in ccns) and h.get("cash_is_list"):
            flags.append(("CASH_IS_LIST", ccn, "cash column repeats the list price (shown as list price only)"))
    return flags, table


def check_anchors(packs: Packs):
    """Per anchor code, setting and kind of bill (roll-up records only): hospitals whose typical price is far from
    the median of the rest. A hospital is flagged when it is an outlier on at least two anchors."""
    hits, spread = collections.defaultdict(list), collections.defaultdict(list)
    for code_type, code in ANCHORS:
        groups = collections.defaultdict(list)
        for r in packs.code_records(code_type, code):
            t = typical(r)
            if t and r.get("neg_max") and (r.get("n_rates") or 0) >= 5 and r["neg_max"] > 50 * t:
                spread[r["ccn"]].append(f"{code_type} {code} {r['setting']}: top rate ${r['neg_max']:,.0f} vs typical ${t:,.0f}")
            if t and t > 0:
                groups[(r["setting"], r.get("billing", "any"))].append((r["ccn"], t))
        for (setting, billing), vals in groups.items():
            if len(vals) < MIN_PEERS or (code_type != "MS-DRG" and setting == "inpatient"):
                continue  # an outpatient code's "inpatient" row is a different, small population
            med = statistics.median(v for _, v in vals)
            for ccn, t in vals:
                if t > ANCHOR_FACTOR * med or t < med / ANCHOR_FACTOR:
                    hits[ccn].append((code, max(t / med, med / t), f"{code_type} {code} {setting}: ${t:,.0f} vs median ${med:,.0f} ({t / med:.1f}x)"))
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
            if smp.get("truncated"):
                continue
            nums = _numbers(smp["raw"])
            for row in smp["parsed"]:
                rows_checked += 1
                for f in NUM_FIELDS:
                    v = row.get(f)
                    if v is not None and not any(abs(v - x) <= 1e-6 * max(1.0, abs(v)) for x in nums):
                        bad.append(f"{f}={v} (row {smp['src_row']}, {smp['kind']})")
        if bad:
            flags.append(("PARSE_MISMATCH", ccn, f"file {qa_file.stem}: {len(bad)} parsed numbers not in the raw row, e.g. " + "; ".join(bad[:3])))
    return flags, files, rows_checked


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
    names = dict(con.execute(f"select distinct on (ccn) ccn, name from read_parquet('{paths.STAGED}/*/hospitals.parquet')").fetchall())
    files = con.execute(f"select distinct mrf_url, ccn from read_parquet('{paths.STAGED}/*/mrf_index.parquet') where http_status = 200").fetchall()
    file_ccn = {file_id(u): c for u, c in files}
    return names, {c for _, c in files}, file_ccn


def region_ccns(region: str) -> set[str]:
    return {c for (c,) in duckdb.connect().execute(f"select ccn from '{paths.STAGED / region / 'hospitals.parquet'}'").fetchall()}


def run(seed: bool = False, quiet_samples: bool = False, ccns: set[str] | None = None, staged_only: bool = False,
        region: str | None = None) -> int:
    """Full run (after a build), or only the staged-data checks for some hospitals (after an ingest that was not
    followed by a build): the rule report, files with no rows, and the raw-versus-parsed sample check."""
    QA.mkdir(parents=True, exist_ok=True)
    tag = "-staged" if staged_only else ""
    week = datetime.date.today().strftime("%G-W%V")
    con = duckdb.connect(config={"memory_limit": "10GB", "temp_directory": str(paths.ensure(paths.DATA / "tmp"))})
    con.execute("set threads = 4")
    names, have_files, file_ccn = staged_universe()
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
    rows, cols = rule_stats(con, week, ccns)
    flags, table = check_rules(rows, cols, hospitals, have_files, ccns)
    f, n_parse_files, n_parse_rows = check_parse(file_ccn, ccns)
    flags += f
    anchor_hits, n_golden, diff_note = {}, 0, "skipped (no build in this run)"
    if not staged_only:
        print("anchors ...", flush=True)
        f, anchor_hits = check_anchors(packs)
        flags += f
        f, n_golden = check_golden(packs, hospitals)
        flags += f
        f, diff_note = check_diff(packs, services)
        flags += f

    if seed:
        seed_known(flags, names)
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
