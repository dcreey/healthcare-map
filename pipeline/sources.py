"""Places other than a hospital's own website that publish its price file: a system that posts every hospital's file under one
predictable address (Kaiser), and public lists of links collected by others (TPAFS). `locate` asks these before it searches the
web, so a hospital behind a bot-protected page can still be found, because the file itself is served openly.

Every candidate is checked by reading the start of the file: a missing file on these sites answers 200 with a web page."""
import asyncio
import csv
import datetime
import re
import time
import io

import httpx

from . import paths

TPAFS_URL = "https://raw.githubusercontent.com/TPAFS/transparency-data/main/price_transparency/hospitals/machine_readable_links.csv"
TPAFS_CACHE = paths.STAGED / "_locate" / "tpafs.csv"
TPAFS_MAX_AGE_DAYS = 30
TPAFS_STALE_BEFORE = "2022"   # the list was last collected in 2022: an address it gives is only a lead

KAISER_FILE = ("https://healthy.kaiserpermanente.org/content/dam/kporg/final/documents/health-plan-documents/coverage-information/"
               "machine-readable/941105628-{slug}-standard-charges-{region}-en.csv")
KAISER_REGIONS = {"CA": ("ncal", "scal"), "OR": ("nw",), "WA": ("nw",), "HI": ("hi",)}
# Kaiser names a hospital's file for its medical center, which CMS spells differently.
KAISER_ALIASES = {"so sacramento": "south sacramento", "west la": "west los angeles", "san diego": "zion",
                  "panorama city": "panorama", "fontana/ontario": "fontana", "orange county - anaheim": "anaheim",
                  "honolulu": "moanalua"}


def kaiser_slugs(name: str, city: str) -> list[str]:
    tail = re.sub(r"^kaiser foundation (hospital|hosp)\b[\s,-]*", "", name.lower()).strip(" -,")
    tail = re.sub(r"\band rehab c.*$", "", tail).strip()
    options = [KAISER_ALIASES.get(tail), tail, KAISER_ALIASES.get(city.lower()), city.lower()]
    slugs = []
    for o in options:
        if not o:
            continue
        s = re.sub(r"[^a-z0-9]+", "-", o).strip("-")
        for slug in (f"{s}-medical-center", s):
            if s and slug not in slugs:
                slugs.append(slug)
    return slugs


async def readable(client: httpx.AsyncClient, url: str) -> bool:
    """True if the start of the file looks like a price file (CSV header or JSON), not a web page."""
    try:
        r = await client.get(url, headers={"Range": "bytes=0-399"})
    except httpx.HTTPError:
        return False
    if r.status_code not in (200, 206):
        return False
    head = r.content[:400].lstrip(b"\xef\xbb\xbf").lstrip().lower()
    return head.startswith((b"hospital_name", b"{", b"[")) and b"<html" not in head


async def kaiser(client: httpx.AsyncClient, h: dict, taken: set[str]) -> str | None:
    if "kaiser" not in h["name"].lower():
        return None
    regions = KAISER_REGIONS.get((h.get("state") or "").upper(), ("ncal", "scal", "nw", "hi"))
    for slug in kaiser_slugs(h["name"], h["city"]):
        for region in regions:
            url = KAISER_FILE.format(slug=slug, region=region)
            if url not in taken and await readable(client, url):
                return url
    return None


def tpafs_links() -> dict[str, str]:
    """ccn -> address from TPAFS's list of hospitals' machine-readable file links (downloaded at most monthly)."""
    if not TPAFS_CACHE.exists() or time.time() - TPAFS_CACHE.stat().st_mtime > TPAFS_MAX_AGE_DAYS * 86400:
        try:
            r = httpx.get(TPAFS_URL, timeout=60, follow_redirects=True)
            r.raise_for_status()
            paths.ensure(TPAFS_CACHE.parent)
            TPAFS_CACHE.write_bytes(r.content)
        except httpx.HTTPError:
            if not TPAFS_CACHE.exists():
                return {}
    links: dict[str, tuple[str, str]] = {}
    for row in csv.DictReader(io.StringIO(TPAFS_CACHE.read_text(errors="replace"))):
        url, ccn = (row.get("machine_readable_url") or "").strip(), (row.get("ccn") or "").strip().zfill(6)
        if url.startswith("http") and ccn.strip("0"):
            when = row.get("entry_date") or ""
            if ccn not in links or when > links[ccn][0]:
                links[ccn] = (when, url)
    return {c: u for c, (_, u) in links.items()}


async def tpafs(client: httpx.AsyncClient, h: dict, links: dict[str, str], taken: set[str], matcher: list[dict]) -> str | None:
    """TPAFS's address for this hospital, only if the file there is this hospital's (its own header names it) and was
    updated in the last 18 months: the list dates from 2022 and many of its files have since been replaced."""
    from . import discover   # circular at import time
    from .build import iso_date
    url = links.get(h["ccn"])
    if not url or url in taken:
        return None
    probe = await discover.probe_mrf(client, asyncio.Semaphore(1), url)
    if probe.get("http_status") != 200 or probe.get("format") not in ("csv", "json"):
        return None
    if h["ccn"] not in {c for c, _, _ in discover.match_mrf(probe, matcher)}:
        return None
    cutoff = (datetime.date.today() - datetime.timedelta(days=548)).isoformat()
    updated = iso_date(probe.get("last_updated_on"))
    if updated and updated < cutoff:
        return None
    return url


async def known_source(client: httpx.AsyncClient, h: dict, links: dict[str, str], taken: set[str], matcher: list[dict]) -> str | None:
    """A price-file address for this hospital from a publisher or list that needs no search, or None."""
    return await kaiser(client, h, taken) or await tpafs(client, h, links, taken, matcher)


# --- hospital websites from other open databases ------------------------------------------------------
# CMS's hospital list has no website column, so `locate` asks the open databases that do. A site they name is only a
# candidate: it still has to publish a cms-hpt.txt, or a price file whose header names the hospital (locate.check_site).

HIFLD_URL = "https://services.arcgis.com/tKsJAIiLjd90D5q2/arcgis/rest/services/hospitals_3_shapefile/FeatureServer/0/query"
WIKIDATA_QUERY = ("SELECT ?hLabel ?site ?cityLabel WHERE { ?h wdt:P31/wdt:P279* wd:Q16917; wdt:P17 wd:Q30; wdt:P856 ?site. "
                  "OPTIONAL{?h wdt:P131 ?city} SERVICE wikibase:label { bd:serviceParam wikibase:language \"en\". } }")
LOCATE_CACHE = paths.STAGED / "_locate"


def _cached(name: str, fetch, max_age_days: int = 30):
    """JSON from LOCATE_CACHE/name, fetched again when older than max_age_days; the old copy if a fetch fails."""
    import json
    f = LOCATE_CACHE / name
    if not f.exists() or time.time() - f.stat().st_mtime > max_age_days * 86400:
        try:
            data = fetch()
            paths.ensure(LOCATE_CACHE)
            f.write_text(json.dumps(data))
        except (httpx.HTTPError, ValueError, KeyError):
            if not f.exists():
                return []
    return json.loads(f.read_text())


def hifld_places(state: str) -> list[dict]:
    """Hospitals in a state with a website, from the HIFLD Open hospitals layer (federal, built from state sources)."""
    def fetch():
        r = httpx.get(HIFLD_URL, timeout=60, params={
            "where": f"STATE='{state}' AND WEBSITE IS NOT NULL AND WEBSITE<>'NOT AVAILABLE'", "f": "json", "resultRecordCount": 2000,
            "outFields": "NAME,ADDRESS,CITY,ZIP,WEBSITE"})
        r.raise_for_status()
        return [f["attributes"] for f in r.json()["features"]]
    return _cached(f"hifld_{state}.json", fetch)


def wikidata_places() -> list[dict]:
    """Every US hospital on Wikidata with an official website."""
    def fetch():
        r = httpx.get("https://query.wikidata.org/sparql", timeout=120, params={"query": WIKIDATA_QUERY, "format": "json"},
                      headers={"User-Agent": "medical-cost-map/0.1 (public price transparency research)"})
        r.raise_for_status()
        return [{"name": b["hLabel"]["value"], "site": b["site"]["value"], "city": b.get("cityLabel", {}).get("value", "")}
                for b in r.json()["results"]["bindings"]]
    return _cached("wikidata_hospitals.json", fetch)


def dolthub_places(state: str) -> list[dict]:
    """DoltHub's community hospital price tables (master 2021 + v3): each hospital's site and price-file link."""
    def fetch():
        rows = []
        r = httpx.get("https://www.dolthub.com/api/v1alpha1/dolthub/hospital-price-transparency/master", timeout=60,
                      params={"q": f"select name, url, city from hospitals where state = '{state}'"})
        r.raise_for_status()
        rows.extend(r.json()["rows"])
        try:
            r3 = httpx.get("https://www.dolthub.com/api/v1alpha1/dolthub/hospital-price-transparency-v3/main", timeout=60,
                           params={"q": f"select name, homepage_url as url, city from hospitals where state = '{state}' and homepage_url is not null"})
            if r3.status_code == 200:
                rows.extend(r3.json().get("rows", []))
        except httpx.HTTPError:
            pass
        return rows
    return _cached(f"dolthub_{state}.json", fetch)


def database_sites(h: dict, hifld: list[dict], wikidata: list[dict], dolthub: list[dict] = ()) -> list[str]:
    """Websites other open databases give for this hospital: HIFLD by ZIP and name, Wikidata and DoltHub by name and town."""
    from rapidfuzz import fuzz
    from .discover import normalize_name
    from .locate import hospital_site
    name = normalize_name(h["name"])
    found = []
    for r in hifld:
        if (r.get("ZIP") or "")[:5] == (h["zip"] or "")[:5] and fuzz.token_set_ratio(name, normalize_name(r.get("NAME") or "")) >= 80:
            found.append(r["WEBSITE"])
    for r in wikidata:
        if fuzz.token_set_ratio(name, normalize_name(r["name"])) >= 88 and (not r["city"] or r["city"].lower() == h["city"].lower()):
            found.append(r["site"])
    for r in dolthub:
        if r.get("url") and fuzz.token_set_ratio(name, normalize_name(r["name"])) >= 88 and (r.get("city") or "").lower() == h["city"].lower():
            found.append(r["url"])
    hosts = []
    for url in found:
        url = url.strip()
        host = hospital_site(url if "//" in url else "https://" + url)
        if host and host not in hosts:
            hosts.append(host)
    return hosts
