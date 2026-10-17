"""Step 2: find each hospital's machine-readable price file (MRF).

Hospitals must publish a cms-hpt.txt at their website root listing each
location's MRF URL (45 CFR 180.50(d)(6)). For every configured domain we fetch
it, read just the first few KB of each listed MRF, parse the file header
(hospital name, address, license, NPIs, version, date), and match it to CMS
hospitals by street address, falling back to a strict name match.

Output: staged/{metro}/mrf_index.parquet, one row per (MRF, matched CCN).
"""

import asyncio
import csv
import datetime
import io
import json
import re
import struct
import zlib
from pathlib import Path
from urllib.parse import parse_qs, urljoin, urlparse

import duckdb
import httpx
from rapidfuzz import fuzz

from . import paths
from .metro import Metro

USER_AGENT = "Mozilla/5.0 (compatible; medical-cost-map/0.1; +public price transparency research)"
# Some hospital sites sit behind bot filters that reject non-browser agents.
BROWSER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36"
HEAD_BYTES = 32 * 1024
NAME_THRESHOLD = 92
STREET_THRESHOLD = 80

_STOPWORDS = {
    "the", "of", "inc", "llc", "dba", "hospital", "hospitals", "medical", "center", "centre",
    "campus", "and", "a", "an", "at", "health", "healthcare", "system",
}
_STREET_ABBR = {
    "street": "st", "avenue": "ave", "av": "ave", "road": "rd", "drive": "dr", "boulevard": "blvd",
    "parkway": "pkwy", "highway": "hwy", "lane": "ln", "court": "ct", "place": "pl",
    "north": "n", "south": "s", "east": "e", "west": "w", "one": "1",
}


# --- cms-hpt.txt -----------------------------------------------------------------

def parse_hpt(text: str) -> list[dict]:
    """Parse cms-hpt.txt: blank-line separated blocks of `key: value` lines."""
    records, cur = [], {}
    for line in text.lstrip("﻿").splitlines() + [""]:
        line = line.strip()
        if not line:
            if cur.get("mrf-url"):
                records.append(cur)
            cur = {}
            continue
        key, sep, value = line.partition(":")
        if sep:
            cur[key.strip().lower()] = value.strip()
    return records


def normalize_url(url: str, base: str) -> str:
    """Resolve the scheme-less and relative links some cms-hpt.txt files contain."""
    url = url.strip().strip('"').replace(" ", "%20")
    if url.startswith("//"):
        return "https:" + url
    if not re.match(r"^https?://", url, re.I):
        if re.match(r"^/?[\w-]+(\.[\w-]+)+/", url):  # host without scheme
            return "https://" + url.lstrip("/")
        return urljoin(base, url)
    return url


async def fetch_hpt(client: httpx.AsyncClient, domain: str) -> tuple[str, list[dict], str]:
    """Return (url, records, error) for the first host variant that serves a valid file."""
    error = ""
    for host in (domain, f"www.{domain}"):
        url = f"https://{host}/cms-hpt.txt"
        try:
            resp = await client.get(url)
            if resp.status_code == 403:
                resp = await client.get(url, headers={"User-Agent": BROWSER_AGENT})
        except httpx.HTTPError as e:
            error = type(e).__name__
            continue
        if resp.status_code != 200:
            error = f"HTTP {resp.status_code}"
            continue
        if records := parse_hpt(resp.text):
            return url, records, ""
        error = "no mrf-url entries (bot wall or not a cms-hpt.txt)"
    return "", [], error


# --- MRF header -----------------------------------------------------------------

def decompress_head(head: bytes) -> tuple[str, bytes]:
    """Return (container, leading bytes of the payload) for plain, gzip or zip heads."""
    if head[:2] == b"\x1f\x8b":
        return "gzip", zlib.decompressobj(31).decompress(head)
    if head[:4] == b"PK\x03\x04":
        method, = struct.unpack("<H", head[8:10])
        name_len, extra_len = struct.unpack("<HH", head[26:30])
        body = head[30 + name_len + extra_len:]
        return "zip", zlib.decompressobj(-15).decompress(body) if method == 8 else body
    return "", head


def sniff_format(payload: bytes, hint: str) -> str:
    text = payload.lstrip(b"\xef\xbb\xbf \t\r\n")
    if text[:1] in (b"{", b"["):
        return "json"
    if text[:1] == b"<":
        return "html"
    if b"hospital_name" in text[:200].lower() or b"," in text[:512]:
        return "csv"
    return "xlsx" if "xlsx" in hint.lower() else "unknown"


def _split(v: str) -> list[str]:
    return [s.strip() for s in v.split("|") if s.strip()] if v else []


def parse_header(fmt: str, payload: bytes) -> dict:
    """Pull the v2/v3 template's general data elements from the first bytes of an MRF."""
    text = payload.decode("utf-8", "replace").lstrip("﻿")
    if fmt == "json":
        # Truncated JSON: grab each top-level field with a targeted regex.
        def field(name):
            m = re.search(rf'"{name}"\s*:\s*("(?:[^"\\]|\\.)*"|\[[^\]]*\]|\{{[^}}]*\}})', text)
            return json.loads(m.group(1)) if m else None
        lic = field("license_information") or {}
        as_list = lambda v: v if isinstance(v, list) else ([v] if v else [])
        return {
            "hospital_name": field("hospital_name") or "",
            "version": field("version") or "",
            "last_updated_on": field("last_updated_on") or "",
            "locations": as_list(field("location_name") or field("hospital_location")),
            "addresses": as_list(field("hospital_address")),
            "license_number": lic.get("license_number", "") if isinstance(lic, dict) else "",
            "license_state": lic.get("state", "") if isinstance(lic, dict) else "",
            "npis": [str(n) for n in as_list(field("type_2_npi"))],
        }
    if fmt == "csv":
        try:
            reader = csv.reader(io.StringIO(text, newline=""))
            rows = [next(reader), next(reader)]
        except (csv.Error, StopIteration):
            return {}
        if len(rows) < 2 or "hospital_name" not in [k.strip().lower() for k in rows[0]]:
            return {}
        # Header names are case- and whitespace-insensitive in practice (e.g. "Hospital_Name").
        hdr = {k.strip().lower().replace(" ", ""): v.strip() for k, v in zip(rows[0], rows[1])}
        lic_key = next((k for k in hdr if k.startswith("license_number")), "")
        return {
            "hospital_name": hdr.get("hospital_name", ""),
            "version": hdr.get("version", ""),
            "last_updated_on": hdr.get("last_updated_on", ""),
            "locations": _split(hdr.get("location_name") or hdr.get("hospital_location", "")),
            "addresses": _split(hdr.get("hospital_address", "")),
            "license_number": hdr.get(lic_key, ""),
            "license_state": lic_key.partition("|")[2].strip(),
            "npis": _split(hdr.get("type_2_npi", "")),
        }
    return {}


def manual_path(url: str) -> Path:
    """`manual:NAME` is a price file a person downloaded in a browser (sites that block scripts) and put in data/raw/manual/."""
    return paths.RAW / "manual" / url.removeprefix("manual:")


def probe_manual(url: str) -> dict:
    path = manual_path(url)
    if not path.exists():
        return {"mrf_url": url, "http_status": 404, "error": f"{path} not found"}
    with path.open("rb") as f:
        head = f.read(HEAD_BYTES)
    try:
        container, payload = decompress_head(head)
    except (zlib.error, struct.error):
        container, payload = "", head
    probe = {"mrf_url": url, "http_status": 200, "final_url": url, "content_type": "", "content_length": path.stat().st_size,
             "content_encoding": "", "last_modified": datetime.datetime.fromtimestamp(path.stat().st_mtime).isoformat(timespec="seconds"),
             "etag": "", "error": "", "container": container, "format": sniff_format(payload, url)}
    return probe | parse_header(probe["format"], payload)


async def probe_mrf(client: httpx.AsyncClient, sem: asyncio.Semaphore, url: str) -> dict:
    """Fetch headers and the first HEAD_BYTES of an MRF, then drop the connection."""
    if url.startswith("manual:"):
        return probe_manual(url)
    async with sem:
        try:
            for agent in (USER_AGENT, BROWSER_AGENT):
                async with client.stream("GET", url, headers={"User-Agent": agent}) as resp:
                    head = b""
                    if resp.status_code == 200:
                        async for chunk in resp.aiter_raw():
                            head += chunk
                            if len(head) >= HEAD_BYTES:
                                break
                    h = resp.headers
                if resp.status_code != 403:
                    break
        except (httpx.HTTPError, ValueError) as e:
            return {"mrf_url": url, "http_status": 0, "error": f"{type(e).__name__}: {e}"[:200]}
    probe = {
        "mrf_url": url,
        "http_status": resp.status_code,
        "final_url": str(resp.url),
        "content_type": h.get("content-type", ""),
        "content_length": int(h["content-length"]) if h.get("content-length", "").isdigit() else None,
        "content_encoding": h.get("content-encoding", ""),
        "last_modified": h.get("last-modified", ""),
        "etag": h.get("etag", ""),
        "error": "",
    }
    if resp.status_code == 200:
        try:
            # aiter_raw skips HTTP content-encoding; undo gzip transfer encoding ourselves.
            container, payload = decompress_head(head)
        except (zlib.error, struct.error):
            container, payload = "", head
        hint = f"{url} {probe['content_type']} {h.get('content-disposition', '')}"
        probe["container"] = container
        probe["format"] = sniff_format(payload, hint)
        probe |= parse_header(probe["format"], payload)
    return probe


# --- matching -----------------------------------------------------------------

def normalize_name(name: str) -> str:
    s = name.lower().replace("&", " and ")
    s = re.sub(r"\bst\.?\s", "saint ", s)
    s = re.sub(r"\bmt\.?\s", "mount ", s)
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    return " ".join(w for w in s.split() if w not in _STOPWORDS)


def parse_address(addr: str) -> tuple[str, str, str]:
    """Return (house number, normalized street, zip5) from a one-line or CMS street address."""
    zip5 = (re.findall(r"\b(\d{5})(?:-\d{4})?\b", addr) or [""])[-1]
    street = addr.split(",")[0].lower()
    street = re.sub(r"[^a-z0-9 ]+", " ", street)
    words = [_STREET_ABBR.get(w, w) for w in street.split()]
    number = words[0] if words and words[0].isdigit() else ""
    return number, " ".join(words[1:] if number else words), zip5


def match_mrf(probe: dict, hospitals: list[dict]) -> list[tuple[str, str, float]]:
    """Return [(ccn, method, score)] for the metro hospitals an MRF covers."""
    matches = {}
    for addr in probe.get("addresses") or []:
        number, street, zip5 = parse_address(addr)
        for h in hospitals:
            if h["zip5"] != zip5:
                continue
            if number and h["number"] and number != h["number"]:
                continue  # same street, different building
            score = fuzz.token_set_ratio(street, h["street"])
            if number and number == h["number"]:
                score = max(score, 95)
            if score >= STREET_THRESHOLD and score > matches.get(h["ccn"], ("", 0))[1]:
                matches[h["ccn"]] = ("address", score)
    if not matches:
        # The file's address didn't match (CMS addresses can be stale) or is missing: fall back to a
        # strict name match, limited to the file's ZIP codes, or to its license state if it has none.
        zips = {parse_address(a)[2] for a in probe.get("addresses") or []} - {""}
        names = [n for n in (probe.get("hospital_name"), *(probe.get("locations") or []), probe.get("location_name")) if n]
        for h in hospitals:
            if zips and h["zip5"] not in zips:
                continue
            if not zips and probe.get("license_state") and probe["license_state"].upper() != h["state"].upper():
                continue
            # Within a ZIP, a subset match ("Valley West" in "NM Valley West Hospital") is safe enough.
            scorer = fuzz.token_set_ratio if zips else fuzz.token_sort_ratio
            score = max((scorer(normalize_name(n), h["norm_name"]) for n in names), default=0)
            if score >= NAME_THRESHOLD:
                matches[h["ccn"]] = ("name", score)
    return [(ccn, method, round(score, 1)) for ccn, (method, score) in matches.items()]


# --- step -----------------------------------------------------------------------

FILE_LINK = re.compile(r"""href=["']([^"']*?(?:standard[-_ ]?charges?|machine[-_ ]readable|chargemaster|price[-_ ]?list|\d{9}_)[^"']*?\.(?:csv|json|zip))["']""", re.I)


PARA_PAGE = re.compile(r"https?://apps\.para-hcfs\.com/PTT/FinalLinks/[A-Za-z0-9_]+\.aspx", re.I)


async def para_files(client, html: str) -> list[str]:
    """Many hospitals' price pages just link to a page on PARA's price tool, whose data is a CSV at a fixed address built from
    the hospital's database name (also what their cms-hpt.txt files point to). Read that name from the tool's page."""
    urls = []
    for page in dict.fromkeys(PARA_PAGE.findall(html)):
        try:
            text = (await client.get(page)).text
        except httpx.HTTPError:
            continue
        for db in dict.fromkeys(re.findall(r"dbName[=:\s\"']+([A-Za-z0-9_]+)", text)):
            urls.append(f"https://apps.para-hcfs.com/PTT/FinalLinks/Reports.aspx?dbName={db}&type=CDMWithoutLabel&fileType=CSV")
    return urls


VENDOR_HOSTS = ("accureg.net", "para-hcfs.com", "nthrive.com", "finthrive.com", "hospitalpricedisclosure.com", "cloudfront.net",
                "wsimg.com", "blob.core.windows.net", "optimizely.com", "sharepoint.com", "amazonaws.com", "zixcentral.com")
_FILE = re.compile(r"\.(?:csv|json|zip)(?:\?|#|$)", re.I)
_MRF_HINT = re.compile(r"standard[-_ ]?charge|charge[-_ ]?master|mrf|machine|price|pricing|\d{9}", re.I)
_NOT_MRF = re.compile(r"shoppable|drg|average|estimat|financial|policy|brochure|sample|template|dictionary", re.I)
_PRICE_PAGE = re.compile(r"price|pricing|transparen|standard[-_ ]?charges|machine[-_ ]readable|charge[-_ ]?master|chargemaster|cost", re.I)


_PARA_REPORT = re.compile(r"para-hcfs\.com/PTT/FinalLinks/Reports\.aspx\?dbName=", re.I)


def unwrap_link(url: str) -> str:
    """Email-security and tracking wrappers (zixcentral, safelinks, ...) carry the real address in a `u`/`url` parameter."""
    q = parse_qs(urlparse(url).query)
    for key in ("u", "url"):
        if key in q and q[key][0].startswith("http") and urlparse(url).netloc != urlparse(q[key][0]).netloc:
            return q[key][0]
    return url


def prefer_one_format(rows: list[dict]) -> list[dict]:
    """A hospital often posts the same file as both CSV and JSON: ingest the JSON, with the CSV as its fallback. Its fields are named, so a hospital's
    column layout (tall or wide, renamed or reordered headers) cannot be misread, which CSV allows."""
    best: dict[tuple, dict] = {}
    out = []
    for r in rows:
        stem = re.sub(r"\.(csv|json|zip)$", "", r["mrf_url"].split("?")[0].rsplit("/", 1)[-1].lower())
        if not r.get("ccn") or not stem or r["mrf_url"].startswith("manual:"):
            out.append(r)
            continue
        key = (r["ccn"], stem)
        if key not in best:
            best[key] = r
            out.append(r)
            continue
        cur = best[key]
        ok = lambda x: x.get("http_status") == 200
        prefer_new = (ok(r) and not ok(cur)) or (ok(r) == ok(cur) and r.get("format") == "json" and cur.get("format") != "json")
        winner, loser = (r, cur) if prefer_new else (cur, r)
        # The other format stays as the winner's fallback: ingest uses it if the preferred file cannot be read.
        winner = winner | ({"alt_url": loser["mrf_url"]} if ok(winner) and ok(loser) else {})
        out[out.index(cur)] = best[key] = winner
    return out


def _registrable(host: str) -> str:
    return ".".join(host.lower().removeprefix("www.").split(".")[-2:])


async def find_files(client, page: str, depth: int = 2, seen: set | None = None) -> list[str]:
    """Price files linked from a hospital's price page: any link to a .csv/.json/.zip that looks like a charge file, a PARA
    tool page's CSV, and, if the page has none, the same on the price-transparency pages it links to (the hospital's own
    or a vendor's, AccuReg, nThrive, ...), up to `depth` hops. What it returns is only a candidate: the caller reads
    each file's header and keeps the ones that belong to the hospital."""
    seen = set() if seen is None else seen
    if page in seen:
        return []
    seen.add(page)
    try:
        resp = await client.get(page, headers={"User-Agent": BROWSER_AGENT})
    except httpx.HTTPError:
        return []
    html, base = resp.text, str(resp.url)
    hrefs = [unwrap_link(normalize_url(h, base)) for h in dict.fromkeys(re.findall(r"(?:href|src|data-href|data-url)=[\"']([^\"'#]+)", html, re.I))]
    hrefs += [u for u in dict.fromkeys(re.findall(r"https?:[^\"'\s<>)\\]+", html)) if u not in hrefs]
    files = [u for u in hrefs if _PARA_REPORT.search(u)]
    files += [u for u in hrefs if _FILE.search(u) and not _NOT_MRF.search(u.rsplit("/", 1)[-1])
             and (_MRF_HINT.search(u.rsplit("/", 1)[-1]) or any(v in u for v in VENDOR_HOSTS))]
    files += await para_files(client, html)
    if files or depth <= 0:
        return list(dict.fromkeys(files))
    here = _registrable(urlparse(base).netloc)
    follow = [u for u in hrefs if _PRICE_PAGE.search(u) and not _FILE.search(u) and u.startswith("http")
              and (_registrable(urlparse(u).netloc) == here or any(v in u for v in VENDOR_HOSTS))][:6]
    for u in follow:
        files += await find_files(client, u, depth - 1, seen)
    return list(dict.fromkeys(files))


async def _repair(client, sem, broken: list[dict], by_url: dict) -> list[dict]:
    """A cms-hpt.txt often keeps pointing at a file the hospital has since moved (404). The page it names as
    `source-page-url` usually links the current file: look there, and list what it links to as further files of the
    same location (matched to a hospital by their own headers like any other)."""
    added = []
    for page in sorted({x["source_page_url"] for x in broken}):
        links = await find_files(client, page)
        probes = await asyncio.gather(*(probe_mrf(client, sem, u) for u in links if u not in by_url))
        for p in probes:
            by_url[p["mrf_url"]] = p
        for x in (b for b in broken if b["source_page_url"] == page):
            for u in links:
                if by_url.get(u, {}).get("http_status") == 200:
                    # Found on a page, not listed by the hospital: matched by its own header, never by an override on the page's listing.
                    added.append(x | {"mrf_url": u, "domain": x["domain"] + " (repaired)",
                                      "location_name": "" if x["location_name"].startswith("ccn:") else x["location_name"]})
    return added


async def _discover(metro: Metro) -> tuple[list[dict], list[dict]]:
    async with httpx.AsyncClient(
        follow_redirects=True, timeout=httpx.Timeout(30, read=60), headers={"User-Agent": USER_AGENT}
    ) as client:
        results = await asyncio.gather(*(fetch_hpt(client, d) for d in metro.domains))
        listings, domains = [], []
        for domain, (hpt_url, records, error) in zip(metro.domains, results):
            domains.append({"domain": domain, "hpt_url": hpt_url, "entries": len(records), "error": error})
            for rec in records:
                listings.append({
                    "domain": domain,
                    "hpt_url": hpt_url,
                    "location_name": rec.get("location-name", ""),
                    "source_page_url": rec.get("source-page-url", ""),
                    "mrf_url": normalize_url(rec["mrf-url"], hpt_url),
                    "contact_email": rec.get("contact-email", ""),
                })
        # Direct price-file links `locate` found for hospitals with no cms-hpt.txt: listed like any other file, matched by CCN.
        for ccn, url in (metro.located_mrfs or {}).items():
            listings.append({"domain": "(located)", "hpt_url": "", "location_name": f"ccn:{ccn}", "source_page_url": "",
                             "mrf_url": url, "contact_email": ""})
        sem = asyncio.Semaphore(12)
        urls = sorted({x["mrf_url"] for x in listings})
        probes = await asyncio.gather(*(probe_mrf(client, sem, u) for u in urls))
        by_url = {p["mrf_url"]: p for p in probes}
        listings += await _repair(client, sem, [x for x in listings if (by_url[x["mrf_url"]].get("http_status") != 200 or by_url[x["mrf_url"]].get("format") in ("html", "unknown")) and x["source_page_url"]], by_url)
    return domains, [x | by_url[x["mrf_url"]] for x in listings]


def matcher_hospitals(metro: Metro) -> list[dict]:
    hospitals = []
    staged = paths.STAGED / metro.id
    for ccn, name, address, state, zip_ in duckdb.connect().execute(
            f"select ccn, name, address, state, zip from '{staged / 'hospitals.parquet'}'").fetchall():
        number, street, _ = parse_address(address)
        hospitals.append({"ccn": ccn, "state": state, "zip5": zip_[:5], "number": number, "street": street,
                          "norm_name": normalize_name(name)})
    return hospitals


def run(metro: Metro, locate_new: bool = True) -> None:
    """Discover from the configured sites, then search for the sites of hospitals still without a price file
    (pipeline/locate.py) and discover again with what was found."""
    _run_once(metro)
    if locate_new:
        from . import locate
        if locate.run(metro):
            metro = Metro.load(metro.id)
            _run_once(metro)
        locate.prune(metro)


def _run_once(metro: Metro) -> None:
    staged = paths.ensure(paths.STAGED / metro.id)
    con = duckdb.connect()
    con.execute(f"create view hospitals as select * from '{staged / 'hospitals.parquet'}'")
    hospitals = matcher_hospitals(metro)

    domains, listings = asyncio.run(_discover(metro))

    # A site that errors this time (a bot wall, a timeout) keeps the files its last good run listed, rather than
    # dropping its hospitals from the index; the report says which were carried over.
    previous = staged / "mrf_listing.parquet"
    failed = [d["domain"] for d in domains if not d["hpt_url"]]
    carried: list[dict] = []
    if failed and previous.exists():
        res = con.execute(f"select * from '{previous}' where domain in ({','.join('?' * len(failed))}) and http_status = 200", failed)
        names = [c[0] for c in res.description]
        carried = [dict(zip(names, r)) for r in res.fetchall()]
        for d in sorted({r['domain'] for r in carried}):
            print(f"  (kept {sum(1 for r in carried if r['domain'] == d)} files of {d} from the previous run: its cms-hpt.txt could not be fetched)")

    rows = []
    for x in listings:
        override = metro.mrf_overrides.get(x["location_name"]) or (x["location_name"][4:] if x["location_name"].startswith("ccn:") else None)
        matches = [(override, "override", 100.0)] if override else match_mrf(x, hospitals)
        for ccn, method, score in matches or [(None, "", 0.0)]:
            rows.append(x | {"ccn": ccn, "match_method": method, "match_score": score})
    con.execute(
        """create table mrf (
            domain varchar, hpt_url varchar, location_name varchar, source_page_url varchar, mrf_url varchar,
            contact_email varchar, http_status int, final_url varchar, content_type varchar,
            content_length bigint, content_encoding varchar, last_modified varchar, etag varchar,
            container varchar, format varchar, error varchar, hospital_name varchar, version varchar,
            last_updated_on varchar, locations varchar[], addresses varchar[], license_number varchar,
            license_state varchar, npis varchar[], ccn varchar, match_method varchar, match_score double, alt_url varchar)"""
    )
    cols = [d[0] for d in con.execute("select * from mrf limit 0").description]
    rows += carried
    rows = prefer_one_format(rows)
    con.executemany(f"insert into mrf values ({','.join('?' * len(cols))})", [[r.get(c) for c in cols] for r in rows])
    dest = staged / "mrf_index.parquet"
    # Only files covering a metro hospital go forward; the full listing is kept for debugging.
    con.execute(f"copy (select * from mrf where ccn is not null order by ccn, mrf_url) to '{dest}' (format parquet)")
    con.execute(f"copy (select * from mrf order by domain, mrf_url) to '{staged / 'mrf_listing.parquet'}' (format parquet)")
    report(con, domains, dest)


def report(con: duckdb.DuckDBPyConnection, domains: list[dict], dest) -> None:
    in_metro = dict(con.execute("select domain, count(distinct mrf_url) from mrf where ccn is not null group by 1").fetchall())
    print(f"\ncms-hpt.txt by domain ({sum(1 for d in domains if d['hpt_url'])}/{len(domains)} found):")
    for d in sorted(domains, key=lambda d: (not d["hpt_url"], d["domain"])):
        status = f"{in_metro.get(d['domain'], 0):>3} metro files / {d['entries']:>3} listed" if d["hpt_url"] else d["error"]
        print(f"  {d['domain']:<28} {status}")

    print("\nmetro price files:")
    print(con.sql("""
        select coalesce(nullif(format, ''), 'unreachable') as format, nullif(container, '') as container,
               version, count(*) as files,
               round(sum(content_length) / 1e9, 2) as known_gb, count(*) filter (where content_length is null) as size_unknown
        from (select distinct mrf_url, format, container, version, content_length from mrf where ccn is not null)
        group by all order by files desc
    """))
    print(con.sql("select match_method, count(distinct ccn) as hospitals from mrf where ccn is not null group by 1"))
    covered, total = con.execute(
        "select count(distinct ccn) filter (where http_status = 200), (select count(*) from hospitals) from mrf"
    ).fetchone()
    print(f"hospitals with a reachable price file: {covered}/{total}  -> {dest}")
    print("\nhospitals without one:")
    for name, city in con.execute(
        "select name, city from hospitals where ccn not in "
        "(select ccn from mrf where http_status = 200 and ccn is not null) order by name"
    ).fetchall():
        print(f"  {name} ({city})")
