"""Step 2b: find the websites of hospitals that `discover` has no price file for.

`discover` only knows the sites listed under `domains:` in config/metros/*.yaml, so a hospital whose website is not on
the list (most independent and critical-access hospitals) is invisible to it. This step searches the web for each
uncovered hospital, checks the candidate sites for a `cms-hpt.txt` (the file every hospital must publish, 45 CFR 180.50)
and, failing that, for a direct link to the price file on the hospital's price-transparency page.

What it finds goes to config/located.yaml (reviewable, committed), which `Metro.load` merges into the metro's domains and
direct price-file URLs. `discover` then reads and matches them like any other site, and drops a located entry whose hospital
still has no matched file. Hospitals not found are remembered for 28 days (staged/_locate/cache.json) so a monthly run
does not search for them again every time. Runs for a new state too: add config/metros/{state}.yaml and run `discover`.
"""

import asyncio
import contextlib
import datetime
import fcntl
import json
import re
import urllib.parse

import duckdb
import httpx
import yaml

from . import discover, paths, sources
from .metro import Metro, closed_ccns, unavailable_ccns

LOCATED = paths.CONFIG / "located.yaml"
RETRY_DAYS = 28   # hospitals not found are searched for again about monthly (a refresh run is monthly)
CACHE_FILE = paths.STAGED / "_locate" / "cache.json"   # one cache for every metro (a hospital can be in two); mirrored with staged/
SITE_SECONDS = 45      # most one candidate website may take
HOSPITAL_SECONDS = 600  # most one hospital's whole search may take (searches are queued behind each other)
# Sites that describe or price hospitals but are not the hospital's own: never a source of its cms-hpt.txt.
NOT_A_HOSPITAL_SITE = (
    "facebook.com", "instagram.com", "linkedin.com", "twitter.com", "x.com", "youtube.com", "yelp.com", "wikipedia.org",
    "healthgrades.com", "usnews.com", "webmd.com", "zocdoc.com", "indeed.com", "glassdoor.com", "mapquest.com", "bbb.org",
    "cms.gov", "medicare.gov", "hhs.gov", "ahd.com", "definitivehc.com", "npidb.org", "npiprofile.com", "turquoise.health",
    "mycarecost.com", "medlyze.com", "payerprice.com", "carepriceguide.com", "hospitalledger.com", "hcris.io",
    "plainprocedure.com", "healthcarebluebook.com", "fairhealthconsumer.org", "hospitalpricingfiles.org", "dolthub.com",
    "github.com", "reddit.com", "bing.com", "google.com", "duckduckgo.com", "amazon.com", "nih.gov", "ncbi.nlm.nih.gov",
    "state.il.us", "illinois.gov", "ohio.gov", "ohio.org", "ilhfs.org", "aha.org", "ohiohospitals.org", "team-iha.org",
    "calhospital.org", "fha.org", "haponline.org", "tha.org", "hanys.org", "gnyha.org", "mha.org", "mhalink.org",
    "wsha.org", "wha.org", "oahhs.org", "cha.com", "azhha.org", "njha.com", "ncha.org", "gha.org", "vhha.com",
    "ihaconnect.org", "mhanet.org", "mnhospitals.org", "kyha.com", "lhaonline.org", "alaha.org", "scha.org",
    "okoha.com", "kha-net.org", "nebha.org", "ihaonline.org", "wvha.org", "ashnha.com", "hah.org", "dcha.org",
    "hospitalassociation.org", "patientrightsadvocate.org", "leapfroggroup.org", "beckershospitalreview.com",
    "fiercehealthcare.com", "modernhealthcare.com", "kff.org", "kffhealthnews.org", "propublica.org",
    "vitals.com", "sharecare.com", "doximity.com", "hipaaspace.com", "opencorporates.com", "guidestar.org",
    "charitynavigator.org", "dnb.com", "zoominfo.com", "bloomberg.com", "crunchbase.com",
)
FILE_LINK = re.compile(r"""href=["']([^"']*?(?:standard[-_ ]?charges?|machine[-_ ]readable|chargemaster|price[-_ ]?list)[^"']*?\.(?:csv|json|zip))["']""", re.I)
STOP = {"hospital", "hospitals", "medical", "center", "centre", "health", "healthcare", "system", "memorial", "regional",
        "community", "general", "inc", "llc", "the", "of", "and", "campus", "dba", "county", "district"}


def tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z]{3,}", (text or "").lower())) - STOP


class Throttled(Exception):
    """The search engine asked us to slow down (or refused): not the same as a query that found nothing."""


def search(client: httpx.Client, query: str) -> list[str]:
    """Result URLs for a query from DuckDuckGo's HTML page ([] when it found nothing). Raises Throttled when the engine
    rate-limits or blocks us, and httpx.HTTPError when it cannot be reached."""
    r = client.post("https://html.duckduckgo.com/html/", data={"q": query}, timeout=25)
    if r.status_code in (202, 403, 418, 429, 503) or (r.status_code == 200 and re.search(r"anomaly|captcha|unusual traffic", r.text, re.I)):
        raise Throttled(f"HTTP {r.status_code}")
    if r.status_code != 200:
        raise httpx.HTTPError(f"HTTP {r.status_code}")
    urls = []
    for link in re.findall(r'class="result__a" href="([^"]+)"', r.text):
        m = re.search(r"uddg=([^&]+)", link)
        urls.append(urllib.parse.unquote(m.group(1)) if m else link)
    return urls


class Searcher:
    """One search at a time for the whole run, a polite gap between them, and a pause that grows each time the engine pushes
    back, before giving up for the rest of the run. The calls are blocking, so they run in a thread: a slow answer must not
    freeze the other hospitals' lookups (and their time limits)."""
    GAP = 3.0                  # seconds between searches
    PAUSES = (30, 60, 120)     # waits after successive pushbacks; a fourth in a row ends the search for this run

    def __init__(self, client: httpx.Client):
        self.client, self.lock, self.dead, self.strikes = client, asyncio.Lock(), False, 0

    async def __call__(self, query: str) -> list[str] | None:
        """Result URLs ([] for none), or None once the search is out of action for this run."""
        async with self.lock:
            while not self.dead:
                await asyncio.sleep(self.GAP)
                try:
                    urls = await asyncio.to_thread(search, self.client, query)
                except Throttled:
                    if self.strikes >= len(self.PAUSES):
                        self.dead = True
                        break
                    await asyncio.sleep(self.PAUSES[self.strikes])
                    self.strikes += 1
                    continue
                except httpx.HTTPError:
                    return []   # this query failed (a timeout): the next one may not
                self.strikes = 0
                return urls
        return None


OVERPASS = "https://overpass-api.de/api/interpreter"
OSM_AGENT = "medical-cost-map/0.1 (public price transparency research)"   # Overpass refuses requests with no named agent


OVERTURE_RELEASE = "2026-12-16.0"   # fallback if S3 release listing is unreachable; see s3://overturemaps-us-west-2/release/
_overture_release_cache: str | None = None


def latest_overture_release() -> str:
    """Return the newest Overture Maps release prefix on S3, falling back to OVERTURE_RELEASE."""
    global _overture_release_cache
    if _overture_release_cache:
        return _overture_release_cache
    try:
        r = httpx.get(
            "https://overturemaps-us-west-2.s3.amazonaws.com/?list-type=2&prefix=release/&delimiter=/",
            timeout=15,
        )
        r.raise_for_status()
        rels = sorted(set(re.findall(r"release/(\d{4}-\d{2}-\d{2}\.\d+)", r.text)))
        if rels:
            _overture_release_cache = rels[-1]
            return _overture_release_cache
    except Exception:
        pass
    _overture_release_cache = OVERTURE_RELEASE
    return _overture_release_cache


def state_bbox(state: str, pad: float = 0.5) -> tuple[float, float, float, float] | None:
    """Compute (min_lon, min_lat, max_lon, max_lat) ± `pad` degrees from a state's geocoded hospitals.parquet."""
    parquet_files = sorted(paths.STAGED.glob("*/hospitals.parquet"))
    if not parquet_files:
        return None
    row = duckdb.connect().execute(
        "select min(lon), min(lat), max(lon), max(lat) from read_parquet(?) "
        "where state = ? and lat is not null and lon is not null",
        [[str(p) for p in parquet_files], state],
    ).fetchone()
    if not row or row[0] is None:
        return None
    min_lon, min_lat, max_lon, max_lat = row
    return (
        max(-180.0, round(min_lon - pad, 4)),
        max(-90.0, round(min_lat - pad, 4)),
        min(180.0, round(max_lon + pad, 4)),
        min(90.0, round(max_lat + pad, 4)),
    )


def overture_places(state: str) -> list[dict]:
    """Overture Maps health-related places in a state that list a website, cached as staged/_locate/overture_{state}_broad.parquet.
    Overture's places (open data: Meta, Microsoft, Foursquare and others) carry a `websites` field that CMS's hospital lists lack.
    Hospitals are often tagged as clinics or medical centers, and clinics and doctors as hospitals, so any health-related place
    counts only when it sits next to a CMS hospital and shares a word with its name (see overture_sites)."""
    cache = CACHE_FILE.parent / f"overture_{state}_broad.parquet"
    if not cache.exists() and (box := state_bbox(state)):
        x0, y0, x1, y1 = box
        cache.parent.mkdir(parents=True, exist_ok=True)
        con = duckdb.connect()
        con.execute("set memory_limit = '3GB'")
        con.execute("install httpfs; load httpfs; set s3_region = 'us-west-2'")
        rel = latest_overture_release()
        src = f"s3://overturemaps-us-west-2/release/{rel}/theme=places/type=place/*"
        con.execute(f"""copy (select names.primary as name, websites[1] as website, (bbox.ymin + bbox.ymax) / 2 as lat, (bbox.xmin + bbox.xmax) / 2 as lon, confidence
            from read_parquet('{src}', hive_partitioning = 1)
            where bbox.xmin between {x0} and {x1} and bbox.ymin between {y0} and {y1} and websites is not null
              and (basic_category in ('hospital', 'medical_center', 'health_and_medical', 'clinic', 'urgent_care_clinic',
                                      'emergency_room', 'rehabilitation_center', 'nursing_home')
                   or regexp_matches(lower(names.primary), 'hospital|medical center|health|regional|memorial|community'))) to '{cache}' (format parquet)""")
    if not cache.exists():
        return []
    cols = ["name", "website", "lat", "lon", "confidence"]
    return [dict(zip(cols, r)) for r in duckdb.connect().execute(f"select * from '{cache}'").fetchall()]


def overture_sites(h: dict, places: list[dict]) -> list[str]:
    """Websites of Overture places within 1.5 km of the hospital whose name shares a word with it, closest first."""
    if h.get("lat") is None or h.get("lon") is None:
        return []
    import math
    want = tokens(h["name"])
    out = []
    for p in places:
        d = 111_000 * math.hypot(p["lat"] - h["lat"], (p["lon"] - h["lon"]) * math.cos(math.radians(h["lat"])))
        if d <= 1500 and want & tokens(p["name"] or "") and (host := hospital_site(p["website"])):
            out.append((d, host))
    return [host for _, host in sorted(out)]


def osm_sites(client: httpx.Client, h: dict) -> list[str]:
    """Websites OpenStreetMap lists for hospitals within 700 m of this hospital's coordinates (an open, keyless source)."""
    if h.get("lat") is None or h.get("lon") is None:
        return []
    q = (f'[out:json][timeout:25];(node["amenity"="hospital"](around:700,{h["lat"]},{h["lon"]});'
         f'way["amenity"="hospital"](around:700,{h["lat"]},{h["lon"]}););out tags center;')
    try:
        r = client.get(OVERPASS, params={"data": q}, headers={"User-Agent": OSM_AGENT}, timeout=40)
        elements = r.json().get("elements", []) if r.status_code == 200 else []
    except (httpx.HTTPError, ValueError):
        return []
    sites = []
    for e in elements:
        tags = e.get("tags", {})
        url = tags.get("website") or tags.get("contact:website") or tags.get("operator:website")
        if url and (host := hospital_site(url if "//" in url else "https://" + url)):
            sites.append((len(tokens(tags.get("name", "")) & tokens(h["name"])), host))
    return [host for _, host in sorted(sites, reverse=True)]


def guessed_sites(h: dict) -> list[str]:
    """Domains a small hospital plausibly uses, built from its name and town (no search needed)."""
    name = [t for t in re.findall(r"[a-z]+", h["name"].lower()) if t not in ("inc", "llc", "dba", "the", "of", "and")]
    core = [t for t in name if t not in STOP] or name
    city = re.sub(r"[^a-z]", "", h["city"].lower())
    bases = {"".join(core[:2]) + "hospital", "".join(core[:1]) + "hospital", city + "hospital", city + "memorial", city + "health",
             "".join(core[:2]) + "health", "".join(core[:2]) + "medicalcenter", "".join(core[:2]) + "regional", city + "hospital" + "".join(core[:1])}
    return [f"{b}.{tld}" for b in sorted(bases) if len(b) > 8 for tld in ("org", "com", "net")][:24]


def hospital_site(url: str) -> str | None:
    host = urllib.parse.urlparse(url).netloc.lower().removeprefix("www.")
    if not host or any(host == d or host.endswith("." + d) for d in NOT_A_HOSPITAL_SITE):
        return None
    return host


def candidates(urls: list[str], hospital: dict) -> list[tuple[str, list[str]]]:
    """Distinct hospital-looking sites from search results, those whose name shares a word with the hospital first,
    each with the result pages found on it."""
    want = tokens(hospital["name"]) | tokens(hospital["city"])
    sites: dict[str, list[str]] = {}
    for u in urls:
        if (host := hospital_site(u)):
            sites.setdefault(host, []).append(u)
    return sorted(sites.items(), key=lambda kv: -len(want & tokens(kv[0].replace(".", " "))))[:4]


async def check_site(client: httpx.AsyncClient, host: str, pages: list[str], hospital: dict, matcher_hospitals: list[dict], crawl: bool = True):
    """('domain', host) if the site publishes a cms-hpt.txt; ('mrf', url) if one of its pages links straight to a price
    file whose header matches this hospital; else None."""
    _, records, _ = await discover.fetch_hpt(client, host)
    fallback = None
    if records:
        # A system's index can exist without listing this hospital (it may have been renamed or added since): accept the
        # domain at once only if some listed location shares words with the hospital's name, else look at its pages too.
        want = tokens(hospital["name"])
        if not crawl or len(want & set().union(*(tokens(r.get("location-name", "")) for r in records))) >= 2 and any(
                len(want & tokens(r.get("location-name", ""))) >= 2 for r in records):
            return "domain", host
        fallback = ("domain", host)
    sem = asyncio.Semaphore(2)
    if not crawl and not pages:
        return None   # a guessed domain: its cms-hpt.txt or nothing, no crawling a site that may not even exist
    for page in pages[:3] or [f"https://{host}/"]:
        for url in await discover.find_files(client, page):
            probe = await discover.probe_mrf(client, sem, url)
            if probe.get("http_status") == 200 and any(c == hospital["ccn"] for c, _, _ in discover.match_mrf(probe, matcher_hospitals)):
                return "mrf", url
    return fallback


def uncovered(metro: Metro) -> list[dict]:
    """Hospitals of this metro with no working price file in any region's index, minus closed ones and those searched recently."""
    con = duckdb.connect()
    covered = {c for (c,) in con.execute(
        f"select distinct ccn from read_parquet('{paths.STAGED}/*/mrf_index.parquet') where http_status = 200").fetchall()}
    cache_file = CACHE_FILE
    cache = json.loads(cache_file.read_text()) if cache_file.exists() else {}
    cutoff = (datetime.date.today() - datetime.timedelta(days=RETRY_DAYS)).isoformat()
    rows = con.execute(f"select ccn, name, address, city, state, zip, lat, lon from '{paths.STAGED / metro.id / 'hospitals.parquet'}' order by name").fetchall()
    return [dict(zip(("ccn", "name", "address", "city", "state", "zip", "lat", "lon"), r)) for r in rows
            if r[0] not in covered and r[0] not in closed_ccns() and r[0] not in unavailable_ccns() and cache.get(r[0], {}).get("at", "") < cutoff]


def load_located() -> dict:
    return (yaml.safe_load(LOCATED.read_text()) if LOCATED.exists() else None) or {}


def save_located(doc: dict) -> None:
    LOCATED.write_text("# Written by `pipeline discover` (pipeline/locate.py): websites and price-file links found for hospitals the\n"
                       "# hand-seeded domains in config/metros/*.yaml did not cover. `for` is the CCN each entry was found for;\n"
                       "# an entry whose hospital still has no matched file after discovery is removed again. Safe to edit.\n"
                       + yaml.safe_dump(doc, sort_keys=True, width=140))


async def _locate(todo: list[dict], matcher_hospitals: list[dict], log) -> dict[str, tuple[str, str] | None]:
    """Find a site for each hospital. Several at a time (the waits are on other people's servers), each with a time limit,
    so one slow site cannot hold up the rest."""
    found: dict[str, tuple[str, str] | None] = {}
    overture: dict[str, list[dict]] = {}
    hifld: dict[str, list[dict]] = {}
    dolthub: dict[str, list[dict]] = {}
    wikidata = await asyncio.to_thread(sources.wikidata_places)
    links = sources.tpafs_links()
    taken: set[str] = set()   # addresses already given to a hospital: one file per hospital here
    sem = asyncio.Semaphore(6)
    osm_slots = asyncio.Semaphore(2)   # Overpass is a shared free service
    with httpx.Client(headers={"User-Agent": discover.USER_AGENT}, follow_redirects=True) as sclient:
        searcher = Searcher(sclient)
        async with httpx.AsyncClient(follow_redirects=True, timeout=httpx.Timeout(15, read=30),
                                     headers={"User-Agent": discover.USER_AGENT}) as client:

            async def checked(host: str, pages: list[str], h: dict, **kw):
                """One site, at most SITE_SECONDS: a slow or dead host must not use up the hospital's whole time."""
                try:
                    return await asyncio.wait_for(check_site(client, host, pages, h, matcher_hospitals, **kw), timeout=SITE_SECONDS)
                except (asyncio.TimeoutError, httpx.HTTPError):
                    return None

            async def one(h: dict):
                result = None
                # 0. A publisher or list with the file's address (no search, no web page to get past)
                if (url := await sources.known_source(client, h, links, taken, matcher_hospitals)):
                    taken.add(url)
                    return ("mrf", url), False
                # 1. Overture and OpenStreetMap's website for the building, 2. a web search, 3. guessed domains
                hosts = [*overture_sites(h, overture[h["state"]]), *sources.database_sites(h, hifld[h["state"]], wikidata, dolthub[h["state"]])]
                if len(hosts) < 2:
                    async with osm_slots:
                        hosts += await asyncio.to_thread(osm_sites, sclient, h)
                for host in list(dict.fromkeys(hosts))[:5]:
                    if (result := await checked(host, [], h)):
                        break
                if not result and not searcher.dead:
                    for query in (f'"{h["name"].title()}" {h["city"].title()} {h["state"]} price transparency standard charges',
                                  f'{h["name"].title()} {h["city"].title()} {h["state"]} hospital website'):
                        urls = await searcher(query)
                        if urls is None:   # the engine is out of action: other sources still run, and this hospital is retried next run
                            break
                        for host, pages in candidates(urls, h):
                            if (result := await checked(host, pages, h)):
                                break
                        if result:
                            break
                blocked = searcher.dead
                if not result:
                    for host in guessed_sites(h):
                        if (result := await checked(host, [], h, crawl=False)):
                            break
                return result, blocked and not result

            async def guarded(h: dict):
                async with sem:
                    try:
                        result, blocked = await asyncio.wait_for(one(h), timeout=HOSPITAL_SECONDS)
                    except (asyncio.TimeoutError, Exception) as e:
                        log(f"  ({h['ccn']} not searched to the end: {type(e).__name__} {str(e)[:100]})")
                        result, blocked = None, True   # not searched to the end: try again next run
                    found[h["ccn"]] = result if result else ("blocked", "") if blocked else None
                    log(f"  {h['ccn']} {h['name'][:38]:38} {h['city'][:14]:14} -> {found[h['ccn']] or 'not found'}")

            for st in {h["state"] for h in todo}:   # the places files are read once, off the event loop
                overture[st] = await asyncio.to_thread(overture_places, st)
                hifld[st] = await asyncio.to_thread(sources.hifld_places, st)
                dolthub[st] = await asyncio.to_thread(sources.dolthub_places, st)
            await asyncio.gather(*(guarded(h) for h in todo))
    return found


@contextlib.contextmanager
def _state_lock():
    """Serialize read-modify-write on config/located.yaml and staged/_locate/cache.json across parallel workers."""
    CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(CACHE_FILE.parent / ".lock", "a+") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def run(metro: Metro, log=print) -> int:
    """Search for this metro's uncovered hospitals; returns how many new config entries were added."""
    todo = uncovered(metro)
    if not todo:
        log("locate: every hospital has a price file or was searched in the last 28 days")
        return 0
    log(f"locate: searching for {len(todo)} hospitals without a price file ...")
    matcher = discover.matcher_hospitals(metro)
    found = asyncio.run(_locate(todo, matcher, log))
    with _state_lock():
        doc = load_located()
        cache_file = CACHE_FILE
        cache = json.loads(cache_file.read_text()) if cache_file.exists() else {}
        today, added = datetime.date.today().isoformat(), 0
        for ccn, res in found.items():
            if res and res[0] == "blocked":
                continue   # the search itself failed: try again next run
            cache[ccn] = {"at": today, "result": res[0] if res else "none"}
            if not res:
                continue
            kind, value = res
            if kind == "domain":
                entry = doc.setdefault("domains", {}).setdefault(metro.id, {})
                if ccn not in entry.setdefault(value, []):
                    entry[value].append(ccn)
                    added += 1
            else:
                doc.setdefault("mrfs", {}).setdefault(metro.id, {})[ccn] = value
                added += 1
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(json.dumps(cache, indent=1, sort_keys=True))
        save_located(doc)
    log(f"locate: {sum(1 for r in found.values() if r and r[0] != 'blocked')} of {len(found)} found, "
        f"{sum(1 for r in found.values() if r and r[0] == 'blocked')} not searched (search blocked)")
    return added


def prune(metro: Metro, log=print) -> None:
    """After discovery: drop located entries whose hospital still has no matched price file, and remember that."""
    with _state_lock():
        doc = load_located()
        covered = {c for (c,) in duckdb.connect().execute(
            f"select distinct ccn from read_parquet('{paths.STAGED}/*/mrf_index.parquet') where http_status = 200").fetchall()}
        cache_file = CACHE_FILE
        cache = json.loads(cache_file.read_text()) if cache_file.exists() else {}
        dropped = 0
        domains = doc.get("domains", {}).get(metro.id, {})
        for host in list(domains):
            if not any(c in covered for c in domains[host]):
                for c in domains[host]:
                    cache[c] = {"at": datetime.date.today().isoformat(), "result": f"no match via {host}"}
                del domains[host]
                dropped += 1
        mrfs = doc.get("mrfs", {}).get(metro.id, {})
        for ccn in [c for c in mrfs if c not in covered]:
            cache[ccn] = {"at": datetime.date.today().isoformat(), "result": "no match via a direct link"}
            del mrfs[ccn]
            dropped += 1
        for key in ("domains", "mrfs"):
            if key in doc and not doc[key].get(metro.id):
                doc[key].pop(metro.id, None)
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(json.dumps(cache, indent=1, sort_keys=True))
        save_located(doc)
    if dropped:
        log(f"locate: dropped {dropped} located entries that matched no hospital")
