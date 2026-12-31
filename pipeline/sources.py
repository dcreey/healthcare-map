"""Alternative MRF and hospital-website sources (Kaiser, TPAFS, HIFLD, Wikidata, DoltHub)."""
import asyncio
import csv
import datetime
import io
import json
import re
import time

import httpx

from . import paths

TPAFS_URL = "https://raw.githubusercontent.com/TPAFS/transparency-data/main/price_transparency/hospitals/machine_readable_links.csv"
TPAFS_CACHE = paths.STAGED / "_locate" / "tpafs.csv"
TPAFS_MAX_AGE_DAYS = 30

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
    from . import discover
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
    return None if updated and updated < cutoff else url


async def known_source(client: httpx.AsyncClient, h: dict, links: dict[str, str], taken: set[str], matcher: list[dict]) -> str | None:
    return await kaiser(client, h, taken) or await tpafs(client, h, links, taken, matcher)


HIFLD_URL = "https://services.arcgis.com/tKsJAIiLjd90D5q2/arcgis/rest/services/hospitals_3_shapefile/FeatureServer/0/query"
WIKIDATA_QUERY = ("SELECT ?hLabel ?site ?cityLabel WHERE { ?h wdt:P31/wdt:P279* wd:Q16917; wdt:P17 wd:Q30; wdt:P856 ?site. "
                  "OPTIONAL{?h wdt:P131 ?city} SERVICE wikibase:label { bd:serviceParam wikibase:language \"en\". } }")
LOCATE_CACHE = paths.STAGED / "_locate"


def _cached(name: str, fetch, max_age_days: int = 30):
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
    def fetch():
        r = httpx.get(HIFLD_URL, timeout=60, params={
            "where": f"STATE='{state}' AND WEBSITE IS NOT NULL AND WEBSITE<>'NOT AVAILABLE'", "f": "json", "resultRecordCount": 2000,
            "outFields": "NAME,ADDRESS,CITY,ZIP,WEBSITE"})
        r.raise_for_status()
        return [f["attributes"] for f in r.json()["features"]]
    return _cached(f"hifld_{state}.json", fetch)


def wikidata_places() -> list[dict]:
    def fetch():
        r = httpx.get("https://query.wikidata.org/sparql", timeout=120, params={"query": WIKIDATA_QUERY, "format": "json"},
                      headers={"User-Agent": "medical-cost-map/0.1 (public price transparency research)"})
        r.raise_for_status()
        return [{"name": b["hLabel"]["value"], "site": b["site"]["value"], "city": b.get("cityLabel", {}).get("value", "")}
                for b in r.json()["results"]["bindings"]]
    return _cached("wikidata_hospitals.json", fetch)


def dolthub_places(state: str) -> list[dict]:
    def fetch():
        r = httpx.get("https://www.dolthub.com/api/v1alpha1/dolthub/hospital-price-transparency/master", timeout=60,
                      params={"q": f"select name, url, city from hospitals where state = '{state}'"})
        r.raise_for_status()
        rows = list(r.json()["rows"])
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
    from rapidfuzz import fuzz
    from .discover import normalize_name
    from .locate import hospital_site
    name, city = normalize_name(h["name"]), h["city"].lower()
    found = [r["WEBSITE"] for r in hifld if (r.get("ZIP") or "")[:5] == (h["zip"] or "")[:5]
             and fuzz.token_set_ratio(name, normalize_name(r.get("NAME") or "")) >= 80]
    found += [r["site"] for r in wikidata if fuzz.token_set_ratio(name, normalize_name(r["name"])) >= 88
              and (not r["city"] or r["city"].lower() == city)]
    found += [r["url"] for r in dolthub if r.get("url") and fuzz.token_set_ratio(name, normalize_name(r["name"])) >= 88
              and (r.get("city") or "").lower() == city]
    hosts = []
    for url in found:
        url = url.strip()
        if (host := hospital_site(url if "//" in url else "https://" + url)) and host not in hosts:
            hosts.append(host)
    return hosts
