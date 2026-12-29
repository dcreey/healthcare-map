"""Hospitals whose price file has to be provided by hand, and how to provide it.

Some hospitals cannot be fetched by a script: a site that blocks robots (403), a download that only a page's own JavaScript
can start, a file at an address nobody lists, a layout we cannot parse, or no site found at all. For each, `pipeline qa` raises
NEEDS_MANUAL_FILE and `python -m pipeline manual` prints what is needed. Providing a file:

    python -m pipeline manual --ccn 141305 --file ~/Downloads/the-export.csv

copies it to data/raw/manual/ and registers it in config/located.yaml as `manual:NAME`; `discover` and `ingest` then read it like
any other file. A manual file is only as fresh as the day it was saved: it is flagged MANUAL_FILE_OLD after 35 days so the monthly
run reminds a person to save a new copy.
"""

import datetime
import json
from pathlib import Path

import duckdb
import yaml

from . import files, locate, paths
from .ingest import file_id
from .metro import closed_ccns, unavailable_ccns

MANUAL_DIR = paths.RAW / "manual"
MAX_AGE_DAYS = 35


def _hospitals():
    con = duckdb.connect()
    return {r[0]: dict(zip(("ccn", "name", "city", "state"), r)) for r in con.execute(
        f"select distinct on (ccn) ccn, name, city, state from read_parquet('{paths.STAGED}/*/hospitals.parquet') order by ccn").fetchall()}


def manual_entries() -> dict[str, str]:
    """ccn -> `manual:NAME` for every file registered by hand."""
    out = {}
    for by_ccn in (locate.load_located().get("mrfs") or {}).values():
        out |= {str(c): u for c, u in by_ccn.items() if str(u).startswith("manual:")}
    return out


def needed() -> list[dict]:
    """Every hospital with no automatically fetched, current price file, with why and where to look."""
    hospitals, closed, manual = _hospitals(), closed_ccns() | unavailable_ccns().keys(), manual_entries()
    con = duckdb.connect()
    listing = con.execute(f"select ccn, mrf_url, source_page_url, domain from read_parquet('{paths.STAGED}/*/mrf_index.parquet') where http_status = 200").fetchall()
    files: dict[str, list[tuple[str, str]]] = {}
    for ccn, url, page, domain in listing:
        files.setdefault(ccn, []).append((url, page or ""))
    metas = {}
    for p in paths.STAGED.glob("*/charges/*.meta.json"):
        m = json.loads(p.read_text())
        cur = metas.get(m["file_id"])
        # A file can be staged under two regions; one good copy is enough.
        if cur is None or (cur.get("error") or cur.get("restored_from_backup")) and not (m.get("error") or m.get("restored_from_backup")):
            metas[m["file_id"]] = m
    out = []
    for ccn, h in sorted(hospitals.items()):
        if ccn in closed:
            continue
        if ccn in manual and (MANUAL_DIR / manual[ccn].removeprefix("manual:")).exists():
            age = (datetime.date.today() - datetime.date.fromtimestamp((MANUAL_DIR / manual[ccn].removeprefix("manual:")).stat().st_mtime)).days
            if age > MAX_AGE_DAYS:
                out.append(h | {"reason": f"manual file is {age} days old: save a new copy", "pages": [], "kind": "MANUAL_FILE_OLD"})
            continue
        mine = files.get(ccn, [])
        states = [metas.get(file_id(u)) for u, _ in mine]
        fresh = [m for m in states if m and not m.get("error") and not m.get("restored_from_backup")]
        if fresh:
            continue
        if not mine:
            reason = "no price file found (discovery and the web search came up empty)"
        else:
            errs = [m.get("error") or ("stale: " + (m.get("last_error") or "")) for m in states if m] or ["not downloaded yet"]
            reason = "download or parse failed: " + errs[0][:140]
        out.append(h | {"reason": reason, "pages": sorted({p for _, p in mine if p}), "kind": "NEEDS_MANUAL_FILE"})
    return out


def metro_for_state(state: str, metros_dir: Path | None = None) -> str:
    """Resolve a 2-letter state code to the metro id covering it in config/metros/*.yaml.

    Prefers a single-state statewide config (`counties: {ST: ["*"]}`), then any statewide config
    covering `state`, then any metro config listing `state`.
    """
    st = (state or "").strip().upper()
    directory = metros_dir or (paths.CONFIG / "metros")
    statewide_multi: str | None = None
    fallback: str | None = None
    for path in sorted(directory.glob("*.yaml")):
        cfg = yaml.safe_load(path.read_text()) or {}
        counties = cfg.get("counties") or {}
        if st not in counties:
            continue
        metro_id = cfg.get("id") or path.stem
        if "*" in (counties.get(st) or []):
            if len(counties) == 1:
                return metro_id
            statewide_multi = statewide_multi or metro_id
        else:
            fallback = fallback or metro_id
    if statewide_multi:
        return statewide_multi
    if fallback:
        return fallback
    raise SystemExit(f"no metro config in {directory} covers state {st!r}")


def add(ccn: str, src: Path) -> Path:
    """Copy `src` into data/raw/manual/ and register it for the hospital's region."""
    hospitals = _hospitals()
    if ccn not in hospitals:
        raise SystemExit(f"no hospital with CCN {ccn}")
    MANUAL_DIR.mkdir(parents=True, exist_ok=True)
    name = f"{ccn}_{src.name}".replace(" ", "_")
    dest = MANUAL_DIR / name
    files.copy(src, dest)   # an unchanged copy keeps its mtime, so `push` doesn't upload it again
    state = hospitals[ccn]["state"]
    metro = metro_for_state(state)
    doc = locate.load_located()
    doc.setdefault("mrfs", {}).setdefault(metro, {})[ccn] = f"manual:{name}"
    locate.save_located(doc)
    print(f"{hospitals[ccn]['name']} ({ccn}): saved {dest} ({dest.stat().st_size / 1e6:.1f} MB), registered under {metro} in config/located.yaml")
    print("run `python -m pipeline discover --metro %s`, then `ingest`, to pick it up" % metro)
    return dest


def report() -> None:
    rows = needed()
    print(f"{len(rows)} hospitals need a price file provided by hand (or a fresh copy of one):\n")
    for r in rows:
        print(f"  {r['ccn']}  {r['name'][:42]:42} {r['city'][:16]:16} {r['state']}  [{r['kind']}]")
        print(f"          {r['reason']}")
        for page in r["pages"][:2]:
            print(f"          page: {page}")
    print("\nprovide one with:  python -m pipeline manual --ccn CCN --file PATH")
    hospitals = _hospitals()
    gone = unavailable_ccns()
    if gone:
        print(f"\n{len(gone)} marked unavailable by a person (not asked for again):")
        for ccn, v in gone.items():
            print(f"  {ccn}  {hospitals.get(ccn, {}).get('name', '?')[:40]:40} [{v['status']}] {v['reason']}")
