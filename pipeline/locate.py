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
import datetime
import json
import re
import urllib.parse

import duckdb
import httpx
import yaml

from . import discover, paths
from .metro import Metro, closed_ccns

LOCATED = paths.CONFIG / "located.yaml"
RETRY_DAYS = 28   # hospitals not found are searched for again about monthly (a refresh run is monthly)
CACHE_FILE = paths.STAGED / "_locate" / "cache.json"   # one cache for every metro (a hospital can be in two); mirrored with staged/
SEARCH_DELAY = 2.0  # seconds between searches: a polite rate for a keyless search page
# Sites that describe or price hospitals but are not the hospital's own: never a source of its cms-hpt.txt.
NOT_A_HOSPITAL_SITE = (
    "facebook.com", "instagram.com", "linkedin.com", "twitter.com", "x.com", "youtube.com", "yelp.com", "wikipedia.org",
    "healthgrades.com", "usnews.com", "webmd.com", "zocdoc.com", "indeed.com", "glassdoor.com", "mapquest.com", "bbb.org",
    "cms.gov", "medicare.gov", "hhs.gov", "ahd.com", "definitivehc.com", "npidb.org", "npiprofile.com", "turquoise.health",
    "mycarecost.com", "medlyze.com", "payerprice.com", "carepriceguide.com", "hospitalledger.com", "hcris.io",
    "plainprocedure.com", "healthcarebluebook.com", "fairhealthconsumer.org", "hospitalpricingfiles.org", "dolthub.com",
    "github.com", "reddit.com", "bing.com", "google.com", "duckduckgo.com", "amazon.com", "nih.gov", "ncbi.nlm.nih.gov",
    "state.il.us", "illinois.gov", "ohio.gov", "ohio.org", "ilhfs.org", "aha.org", "ohiohospitals.org", "team-iha.org",
)
FILE_LINK = re.compile(r"""href=["']([^"']*?(?:standard[-_ ]?charges?|machine[-_ ]readable|chargemaster|price[-_ ]?list)[^"']*?\.(?:csv|json|zip))["']""", re.I)
STOP = {"hospital", "hospitals", "medical", "center", "centre", "health", "healthcare", "system", "memorial", "regional",
        "community", "general", "inc", "llc", "the", "of", "and", "campus", "dba", "county", "district"}


def tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z]{3,}", (text or "").lower())) - STOP


def search(client: httpx.Client, query: str) -> list[str] | None:
    """Result URLs for a query from DuckDuckGo's HTML page; None if the search itself failed (blocked, offline)."""
    try:
        r = client.post("https://html.duckduckgo.com/html/", data={"q": query}, timeout=25)
    except httpx.HTTPError:
        return None
    if r.status_code != 200:
        return None
    urls = []
    for link in re.findall(r'class="result__a" href="([^"]+)"', r.text):
        m = re.search(r"uddg=([^&]+)", link)
        urls.append(urllib.parse.unquote(m.group(1)) if m else link)
    return urls or None


OVERPASS = "https://overpass-api.de/api/interpreter"
OSM_AGENT = "medical-cost-map/0.1 (public price transparency research)"   # Overpass refuses requests with no named agent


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


async def check_site(client: httpx.AsyncClient, host: str, pages: list[str], hospital: dict, matcher_hospitals: list[dict]):
    """('domain', host) if the site publishes a cms-hpt.txt; ('mrf', url) if one of its pages links straight to a price
    file whose header matches this hospital; else None."""
    _, records, _ = await discover.fetch_hpt(client, host)
    if records:
        return "domain", host
    sem = asyncio.Semaphore(2)
    for page in pages[:3] or [f"https://{host}/"]:
        for url in await discover.find_files(client, page):
            probe = await discover.probe_mrf(client, sem, url)
            if probe.get("http_status") == 200 and any(c == hospital["ccn"] for c, _, _ in discover.match_mrf(probe, matcher_hospitals)):
                return "mrf", url
    return None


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
            if r[0] not in covered and r[0] not in closed_ccns() and cache.get(r[0], {}).get("at", "") < cutoff]


def load_located() -> dict:
    return (yaml.safe_load(LOCATED.read_text()) if LOCATED.exists() else None) or {}


def save_located(doc: dict) -> None:
    LOCATED.write_text("# Written by `pipeline discover` (pipeline/locate.py): websites and price-file links found for hospitals the\n"
                       "# hand-seeded domains in config/metros/*.yaml did not cover. `for` is the CCN each entry was found for;\n"
                       "# an entry whose hospital still has no matched file after discovery is removed again. Safe to edit.\n"
                       + yaml.safe_dump(doc, sort_keys=True, width=140))


async def _locate(todo: list[dict], matcher_hospitals: list[dict], log) -> dict[str, tuple[str, str] | None]:
    found: dict[str, tuple[str, str] | None] = {}
    search_dead = False   # once the search page throttles us, stop asking it for the rest of the run
    with httpx.Client(headers={"User-Agent": discover.BROWSER_AGENT}, follow_redirects=True) as sclient:
        async with httpx.AsyncClient(follow_redirects=True, timeout=httpx.Timeout(20, read=40),
                                     headers={"User-Agent": discover.USER_AGENT}) as client:
            for h in todo:
                result, blocked = None, search_dead
                # 1. OpenStreetMap's website for the building, 2. a web search, 3. guessed domains
                for host in osm_sites(sclient, h):
                    if (result := await check_site(client, host, [], h, matcher_hospitals)):
                        break
                await asyncio.sleep(1.0)
                for query in () if result or search_dead else (f'"{h["name"].title()}" {h["city"].title()} {h["state"]} price transparency standard charges',
                              f'{h["name"].title()} {h["city"].title()} {h["state"]} hospital website'):
                    urls = search(sclient, query)
                    await asyncio.sleep(SEARCH_DELAY)
                    if urls is None:   # throttled or blocked: stop searching this run, other sources still run
                        blocked = search_dead = True
                        break
                    for host, pages in candidates(urls, h):
                        result = await check_site(client, host, pages, h, matcher_hospitals)
                        if result:
                            break
                    if result:
                        break
                if not result:
                    for host in guessed_sites(h):
                        if (result := await check_site(client, host, [], h, matcher_hospitals)):
                            break
                found[h["ccn"]] = result if result else ("blocked", "") if blocked else None
                log(f"  {h['ccn']} {h['name'][:38]:38} {h['city'][:14]:14} -> {found[h['ccn']] or 'not found'}")
    return found


def run(metro: Metro, log=print) -> int:
    """Search for this metro's uncovered hospitals; returns how many new config entries were added."""
    todo = uncovered(metro)
    if not todo:
        log("locate: every hospital has a price file or was searched in the last 28 days")
        return 0
    log(f"locate: searching for {len(todo)} hospitals without a price file ...")
    matcher = discover.matcher_hospitals(metro)
    found = asyncio.run(_locate(todo, matcher, log))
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
