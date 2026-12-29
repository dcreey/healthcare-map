"""Step: the places each price file covers, beyond the CMS hospital it was matched to.

A price file is for one license, but its header lists every site the license covers: Northwestern's
McHenry file also covers its Huntley and Woodstock hospitals, a UChicago file its children's hospital, a
health system's file dozens of clinics. Prices are the same for every site in a file, so each site we
keep is a map pin that shares the parent hospital's prices.

Kept: other hospital campuses, emergency departments, behavioral health units and rehabilitation
units, in the states we cover. Dropped: clinics, urgent care, hospice, home care and the like.

Input:  staged/*/mrf_index.parquet (`locations`/`addresses` come from the file headers, see discover.py)
Output: staged/_national/sites.parquet, one row per site, plus `primary` rows that give a CMS hospital
        the name its own file uses for it (CMS still lists "PALOS COMMUNITY HOSPITAL"; the file says
        "Northwestern Medicine Palos Hospital"). Geocodes are cached in staged/_national/site_geocodes.parquet.
"""

import csv
import hashlib
import re

import duckdb
import httpx
import yaml
from rapidfuzz import fuzz

from . import paths
from .discover import STREET_THRESHOLD, normalize_name, parse_address
from .hospitals import fetch_zcta_gazetteer, geocode

# What a site is, from its name. Checked in this order; the first match wins.
UNIT = re.compile(r"swing|\bacu\b|\bswg\b|almost home", re.I)  # bed types and the like, not places
BEHAVIORAL = re.compile(r"psych|behavior|mental|geri.?psych|detox|addiction|substance|\bbhc\b|\bbhu\b|counsel", re.I)
EMERGENCY = re.compile(r"emergency|\bER\b|\bED\b|free.?standing", re.I)
URGENT = re.compile(r"urgent|immediate care|walk.?in|express|convenient|after.?hours", re.I)
OTHER = re.compile(r"hospice|home ?care|home health|dialysis|infusion|cancer|oncology|pharmacy|ambulance|transport|equipment", re.I)
REHAB = re.compile(r"rehab|therapy|physical med", re.I)
DIAGNOSTIC = re.compile(r"imaging|radiolog|laborator|\blab\b|\bmri\b|\bct\b|mammo|x-?ray|diagnostic|sleep|pathology", re.I)
SURGERY = re.compile(r"surgery cent|surgical|\basc\b|surgicenter", re.I)
CLINIC = re.compile(r"(?<!cleveland )(?<!mayo )clinic|physician|medical group|primary care|family (health|medicine)|wellness|employer|occupational|"
                    r"dental|vision|optical|medical office|medical plaza|associates|practice|women'?s health", re.I)
# Names that could as easily be the hospital itself ("Lima Memorial Health System"): treated like a campus.
HOSPITAL = re.compile(r"hospital|medical cent|health system|children|campus", re.I)
KINDS = ("emergency", "urgent", "clinic", "diagnostic", "surgery", "behavioral", "rehab", "other")  # can share a hospital's address; campuses can't

GEOCODES = paths.NATIONAL / "site_geocodes.parquet"
SITES = paths.NATIONAL / "sites.parquet"


def classify(name: str) -> tuple[str, bool] | None:
    """(kind, explicit): emergency / urgent / clinic / diagnostic / surgery / behavioral / rehab / other,
    or campus (another hospital); None for what isn't a place (bed types). `explicit` is False for a
    generic name ("Kettering Health Hamilton") that may well be the hospital itself."""
    if UNIT.search(name):
        return None
    if re.search(r"hospital\s*(&|and)\s*clinics", name, re.I):
        return "campus", False  # "Carlinville Area Hospital & Clinics": the hospital, under its health-system name
    hospitalish = re.search(r"\bhosp\b|hospital|medical cent", name, re.I)
    for kind, pattern in (("behavioral", BEHAVIORAL), ("emergency", EMERGENCY), ("urgent", URGENT), ("other", OTHER),
                          ("rehab", REHAB), ("diagnostic", DIAGNOSTIC), ("surgery", SURGERY), ("clinic", CLINIC)):
        if pattern.search(name):
            if kind == "other" and hospitalish:
                return "campus", False  # a cancer hospital is a hospital
            return kind, True
    return "campus", False  # no clue in the name: a place the file lists, kept like a campus unless it is the hospital itself


def same_hospital(a: str, b: str) -> bool:
    """True if one name's distinctive words all appear in the other ("Northwestern Medicine Palos Hospital"
    vs CMS's "PALOS COMMUNITY HOSPITAL"): the same hospital, renamed or rebranded."""
    drop = {"community"}
    ta, tb = set(normalize_name(a).split()) - drop, set(normalize_name(b).split()) - drop
    return bool(ta and tb) and (ta <= tb or tb <= ta or fuzz.token_set_ratio(" ".join(sorted(ta)), " ".join(sorted(tb))) >= 92)


def split_address(addr: str) -> tuple[str, str, str, str]:
    """(street, city, state, zip5) from the one-line addresses in price files; empty strings if unparseable."""
    m = re.search(r"([A-Za-z]{2})[\s,]*(\d{5})(?:-\d{4})?\s*$", addr.strip())
    if not m:
        return "", "", "", ""
    head = addr[: m.start()].strip(" ,")
    parts = [p.strip() for p in head.split(",") if p.strip()]
    if len(parts) >= 2:
        return ", ".join(parts[:-1]), parts[-1], m.group(1).upper(), m.group(2)
    words = head.split()  # "251 Huron St Chicago": no commas, so the city is the last word
    return " ".join(words[:-1]), words[-1] if words else "", m.group(1).upper(), m.group(2)


def clean(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def file_sites(locations: list[str], addresses: list[str]) -> list[tuple[str, str]]:
    """(name, address) pairs from a file header. Lists of unequal length can't be paired reliably, so the
    addresses stand alone and take the name at the same position (or the first)."""
    locations, addresses = [clean(x) for x in locations], [clean(x) for x in addresses]
    if len(locations) == len(addresses):
        return list(zip(locations, addresses))
    return [((locations[i] if i < len(locations) else (locations[0] if locations else "")), a)
            for i, a in enumerate(addresses)]


def address_key(addr: str) -> tuple[str, str, str]:
    number, street, zip5 = parse_address(addr)
    return number, street, zip5


def run() -> None:
    con = duckdb.connect()
    idx = con.execute("""
        select mrf_url, list(distinct ccn) as ccns, any_value(locations) as locations, any_value(addresses) as addresses
        from read_parquet(?) where http_status = 200 group by mrf_url""",
        [str(paths.STAGED / "*" / "mrf_index.parquet")]).fetchall()
    hospitals = con.execute("""
        select distinct on (ccn) ccn, name, address, state, zip, lat, lon
        from read_parquet(?) order by ccn""", [str(paths.STAGED / "*" / "hospitals.parquet")]).fetchall()
    h_by = {h[0]: h for h in hospitals}
    states = {h[3] for h in hospitals}
    known = [(h[0], *address_key(f"{h[2]}, {h[4]}"), normalize_name(h[1])) for h in hospitals]  # ccn, number, street, zip5, name
    cms_name = {h[0]: h[1] for h in hospitals}

    def hospital_at(address: str) -> str | None:
        number, street, zip5 = address_key(address)
        best = None
        for ccn, n, s, z, _ in known:
            if z != zip5 or (number and n and number != n):
                continue
            score = max(fuzz.token_set_ratio(street, s), 95 if number and number == n else 0)
            if score >= STREET_THRESHOLD and (best is None or score > best[0]):
                best = (score, ccn)
        return best[1] if best else None

    candidates = []  # dicts, before geocoding
    primary = {}  # ccn -> name the hospital's own file uses
    for url, ccns, locs, addrs in idx:
        sites = file_sites(locs or [], addrs or [])
        by_address: dict[tuple, dict[str, list[str]]] = {}
        for name, addr in sites:
            street, city, state, zip5 = split_address(addr)
            if not (name and street and state in states):
                continue
            got = classify(name)
            kind, explicit = got if got else (None, True)
            # One name on many addresses ("Blessing Hospital" at a dozen offices) labels a health system's
            # locations rather than naming a hospital campus: a clinic, told apart by its street.
            repeated = bool(kind) and sum(1 for n, _ in sites if n == name) > 1
            if repeated:
                if kind == "campus":
                    kind = "clinic"
                name = f"{name} - {street}"
            if kind:
                by_address.setdefault((address_key(addr), addr), {}).setdefault(kind, []).append((name, explicit, repeated))
        for (key, addr), kinds in by_address.items():
            at = hospital_at(addr)
            street, city, state, zip5 = split_address(addr)
            for kind, entries in kinds.items():
                names, explicit = [n for n, _, _ in entries], any(e for _, e, _ in entries)
                repeated = any(r for _, _, r in entries)
                name = sorted(set(names), key=lambda n: (len(n), n))[0] if kind != "campus" else names[0]
                if at and not explicit:
                    # The hospital itself. If its file calls it something recognisable but different from
                    # CMS's name, that is its current name.
                    if at in ccns and not repeated and names.count(name) == 1:
                        if same_hospital(name, cms_name[at]):
                            primary[at] = name
                    continue
                if at and at not in ccns and kind not in KINDS:
                    continue
                candidates.append({"mrf_url": url, "ccns": ccns, "at": at if at in ccns else None, "name": name, "kind": kind, "explicit": explicit, "repeated": repeated,
                                   "address": addr, "street": street, "city": city, "state": state, "zip": zip5})

    geocoded = _geocode(candidates)
    rows = []
    for c in candidates:
        lat, lon, approx = geocoded.get(c["address"], (None, None, True))
        if lat is None:
            continue
        # Parent: the hospital the site sits at (units), else the nearest hospital of the file.
        parent = c["at"] or min(c["ccns"], key=lambda k: _miles(h_by[k][5], h_by[k][6], lat, lon))
        if not c["explicit"]:
            # The hospital itself, listed under an address CMS spells differently: same place, so no new pin
            # (but its file's name for it is still its current name).
            same = [k for k in c["ccns"] if same_hospital(c["name"], cms_name[k])]
            if same:
                if not c["repeated"]:  # a name used at many addresses says nothing about what this hospital is called
                    primary.setdefault(same[0], c["name"])
                continue
            if any((_miles(h_by[k][5], h_by[k][6], lat, lon) < 0.4 and not approx) or (approx and h_by[k][4][:5] == c["zip"])
                   for k in c["ccns"]):
                continue
        sid = hashlib.sha1(f"{c['address']}|{c['kind']}".lower().encode()).hexdigest()[:6]
        rows.append((parent, f"{parent}~{sid}", c["name"], c["kind"], c["address"], c["street"], c["city"], c["state"], c["zip"], lat, lon, approx,
                     c["mrf_url"], (not c["explicit"]) or c["repeated"]))
    rows = list({r[1]: r for r in rows}.values())
    for ccn, name in primary.items():
        rows.append((ccn, ccn, name, "primary", None, None, None, None, None, None, None, False, None, False))
    paths.ensure(paths.NATIONAL)
    con.execute("create table s (parent varchar, id varchar, name varchar, kind varchar, address varchar, street varchar, "
                "city varchar, state varchar, zip varchar, lat double, lon double, approx boolean, mrf_url varchar, guess boolean)")
    con.executemany("insert into s values (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    con.execute(f"copy (select * from s order by parent, kind, name) to '{SITES}' (format parquet)")
    counts = dict(con.execute("select kind, count(*) from s group by 1 order by 2 desc").fetchall())
    print(f"sites: {counts} -> {SITES}")


def _miles(lat1, lon1, lat2, lon2) -> float:
    return ((lat1 - lat2) ** 2 + ((lon1 - lon2) * 0.75) ** 2) ** 0.5 * 69 if None not in (lat1, lon1) else 1e9


def _geocode(candidates: list[dict]) -> dict[str, tuple[float, float, bool]]:
    """address -> (lat, lon, approximate). Census batch geocoder, ZIP centroid where it finds no match."""
    con = duckdb.connect()
    cached = {}
    if GEOCODES.exists():
        cached = {a: (la, lo, ap) for a, la, lo, ap in con.execute(f"select address, lat, lon, approx from '{GEOCODES}'").fetchall()}
    todo = [c for c in candidates if c["address"] not in cached]
    seen = {}
    for c in todo:
        seen.setdefault(c["address"], c)
    if seen:
        ids = {str(i): a for i, a in enumerate(seen)}
        rows = [(i, seen[a]["street"], seen[a]["city"], seen[a]["state"], seen[a]["zip"]) for i, a in ids.items()]
        with httpx.Client(follow_redirects=True, timeout=300) as client:
            hits = geocode(client, rows)
            zcta_path = fetch_zcta_gazetteer(client)
        zips = {}
        for line in zcta_path.read_text().splitlines()[1:]:
            f = line.split("\t")
            zips[f[0].strip()] = (float(f[5]), float(f[6]))
        for i, a in ids.items():
            if i in hits:
                cached[a] = (*hits[i], False)
            elif seen[a]["zip"] in zips:
                cached[a] = (*zips[seen[a]["zip"]], True)
        paths.ensure(paths.NATIONAL)
        con.execute("create table g (address varchar, lat double, lon double, approx boolean)")
        con.executemany("insert into g values (?,?,?,?)", [(a, *v) for a, v in cached.items()])
        con.execute(f"copy g to '{GEOCODES}' (format parquet)")
    return cached


def attach(hospitals: list[dict]) -> None:
    """Add to each hospital (a dict as published in hospitals.json) the other places its price file covers
    as `sites`, and, where its own file names it differently from CMS, the file's name as `name` (CMS's
    stays as `cms_name`)."""
    if not SITES.exists():
        return
    found = duckdb.connect().execute(
        f"select parent, id, name, kind, street, city, state, zip, lat, lon, approx, guess from '{SITES}' order by parent, kind, name"
    ).fetchall()
    names, by_parent = {}, {}
    for parent, sid, name, kind, street, city, state, zip5, lat, lon, approx, guess in found:
        if kind == "primary":
            names[parent] = name
            continue
        site = {"id": sid, "name": name, "kind": kind, "address": street, "city": city, "state": state,
                "zip": zip5, "lat": round(lat, 5), "lon": round(lon, 5)}
        if approx:
            site["approx"] = True
        if guess:
            site["guess"] = True  # its kind was worked out from a generic or repeated name
        by_parent.setdefault(parent, []).append(site)
    for h in hospitals:
        h["name"] = h.pop("cms_name", h["name"])  # start again from CMS's name, so this can be re-run
        if h["ccn"] in names:
            squash = lambda x: re.sub(r"[^a-z0-9]", "", x.lower())
            if squash(h["name"]) != squash(names[h["ccn"]]):
                h["cms_name"] = h["name"]  # only a real rename: not just CMS's capitals
            h["name"] = names[h["ccn"]]
        if h["ccn"] in by_parent:
            h["sites"] = by_parent[h["ccn"]]


# --- which kinds of place make sense for what was searched (config/site_kinds.yaml) ------------------

_RELEVANCE = None
_RBCS = None


def _relevance() -> dict:
    global _RELEVANCE
    if _RELEVANCE is None:
        _RELEVANCE = yaml.safe_load((paths.CONFIG / "site_kinds.yaml").read_text())
    return _RELEVANCE


def _with_hospital(kinds: list[str]) -> list[str]:
    known = _relevance()["kinds"]
    return [k for k in known if k == "hospital" or k in kinds]


def service_kinds(service: dict) -> list[str]:
    """Kinds of place to show by default for a curated service."""
    cfg = _relevance()
    return _with_hospital(cfg["services"].get(service["id"]) or cfg["service_categories"].get(service.get("category")) or ["hospital"])


def code_kinds(code_type: str, code: str) -> list[str]:
    """Kinds of place to show by default for a billing code on its own."""
    global _RBCS
    cfg = _relevance()
    if code_type in ("MS-DRG", "APR-DRG"):
        base = code.split("-")[0]
        n = int(base) if base.isdigit() else 0
        behavioral = 876 <= n <= 897 if code_type == "MS-DRG" else 740 <= n <= 776
        rehab = code_type == "MS-DRG" and 945 <= n <= 946
        return _with_hospital(cfg["drg"]["behavioral" if behavioral else "rehab" if rehab else "default"])
    if _RBCS is None:
        with open(paths.CONFIG / "rbcs.csv", newline="") as f:
            _RBCS = {r["code"]: (r["category"], r["subcategory"]) for r in csv.DictReader(f)}
    category, subcategory = _RBCS.get(code, ("", ""))
    by = cfg["codes"]
    kinds = by.get(f"{category}/{subcategory}") or by.get(category) or ["hospital"]
    # Psychotherapy and other behavioral health codes sit under E&M; the RBCS subcategory already says so.
    return _with_hospital(kinds)
