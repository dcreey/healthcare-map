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

from . import paths, render
from .metro import Metro

# Every request says what it is, including to sites whose bot filters refuse it: we never pose as a browser.
# A refused file is recorded as an error and can be added by hand (`manual:`).
USER_AGENT = "Mozilla/5.0 (compatible; medical-cost-map/0.1; +https://medical-costs.usefulailab.org)"
HEAD_BYTES = 32 * 1024
NAME_THRESHOLD = 92
STREET_THRESHOLD = 80

_STOPWORDS = {
    "the", "of", "inc", "llc", "dba", "hospital", "hospitals", "hosp", "hospi", "medical", "med", "center", "centre",
    "ctr", "campus", "and", "a", "an", "at", "health", "healthcare", "system",
}
_STREET_ABBR = {
    "street": "st", "avenue": "ave", "av": "ave", "road": "rd", "drive": "dr", "boulevard": "blvd",
    "parkway": "pkwy", "prkw": "pkwy", "prkwy": "pkwy", "pkway": "pkwy",
    "highway": "hwy", "freeway": "fwy", "expressway": "expy", "route": "rte", "rt": "rte",
    "lane": "ln", "court": "ct", "place": "pl", "township": "twp", "twnshp": "twp",
    "north": "n", "south": "s", "east": "e", "west": "w", "one": "1",
    "northeast": "ne", "northwest": "nw", "southeast": "se", "southwest": "sw", "circle": "cir", "trail": "trl",
    "terrace": "ter", "suite": "ste", "building": "bldg", "medical": "med", "center": "ctr",
    "first": "1st", "second": "2nd", "third": "3rd", "fourth": "4th", "fifth": "5th",
    "sixth": "6th", "seventh": "7th", "eighth": "8th", "ninth": "9th", "tenth": "10th",
    "eleventh": "11th", "twelfth": "12th", "thirteenth": "13th", "fourteenth": "14th", "fifteenth": "15th",
    "sixteenth": "16th", "seventeenth": "17th", "eighteenth": "18th", "nineteenth": "19th", "twentieth": "20th",
}
_STREET_SUFFIXES = {"st", "ave", "rd", "dr", "blvd", "pkwy", "hwy", "fwy", "expy", "rte", "ln", "ct", "pl", "cir", "trl", "ter"}
_SPECIALTY_FACILITY = re.compile(
    r"\b(?:rehab|rehabilitation|behavioral|psychiatric|psych|post[- ]acute|ambsurg|ambulatory surgery|surgery center|endoscopy)\b",
    re.I,
)
_GENERIC_NAMES = {
    "good samaritan", "memorial", "methodist", "baptist", "mercy", "presbyterian", "community", "general", "regional",
    "alliance", "jackson", "holy cross", "saint mary", "saint marys", "saint luke", "saint lukes", "saint joseph",
    "saint josephs", "saint francis", "saint vincent", "saint anthony", "saint elizabeth", "saint john", "saint johns",
    "samaritan", "university", "providence", "adventist", "sacred heart", "trinity", "children", "childrens",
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
            resp = await client.get(url, headers={"User-Agent": USER_AGENT})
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
        for attempt in (1, 2):   # a dropped connection is common on the big-file hosts: ask once more before giving up
            try:
                async with client.stream("GET", url, headers={"User-Agent": USER_AGENT}) as resp:
                    head = b""
                    if resp.status_code == 200:
                        async for chunk in resp.aiter_raw():
                            head += chunk
                            if len(head) >= HEAD_BYTES:
                                break
                    h = resp.headers
                break
            except (httpx.HTTPError, ValueError) as e:
                if attempt == 2:
                    return {"mrf_url": url, "http_status": 0, "error": f"{type(e).__name__}: {e}"[:200]}
                await asyncio.sleep(2)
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
    # A parenthetical is usually the former or legal name: "Ascension St. Vincent's Southside (St. Luke's Hospital)".
    name = re.sub(r"\([^)]*\)", " ", name)
    s = name.lower().replace("&", " and ")
    s = re.sub(r"\bst\.?\s", "saint ", s)
    s = re.sub(r"\bmt\.?\s", "mount ", s)
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    return " ".join(w for w in s.split() if w not in _STOPWORDS)


def _strip_street_suffix(street: str) -> str:
    words = [w for w in street.split() if w not in _STREET_SUFFIXES]
    return " ".join(words) if words else street


def parse_address(addr: str) -> tuple[str, str, str]:
    """Return (house number, normalized street, zip5) from a one-line or CMS street address."""
    zip5 = (re.findall(r"\b(\d{5})(?:-?\d{4})?\b", addr) or [""])[-1]
    # Some files prepend a hospital name ("Essentia Health Fargo, 3000 32nd Ave S") or CMS has a PO Box before the street
    # ("P O BOX 1990, 10 EAST 31ST, KEARNEY NE"): pick the first comma-segment that looks like a street address.
    segs = [s.strip(" \"'") for s in addr.split(",") if s.strip(" \"'")]
    street = segs[0] if segs else ""
    if len(segs) > 1 and (re.match(r"^(?:p\.?\s*o\.?\s*)?box\b", street, re.I) or not re.match(r"^(?:[nsew]\.?\s+)?\d", street, re.I)):
        for seg in segs[1:]:
            if re.match(r"^(?:[nsew]\.?\s+)?\d", seg, re.I):
                street = seg
                break
    street = street.lower()
    # Collapse punctuated compound directionals ("N.E." -> "ne", "S.W." -> "sw") before stripping punctuation.
    street = re.sub(r"\b([nsew])\.\s*([nsew])\.?\b", r"\1\2", street)
    # Separate house number glued to directional ("320W 18th St" -> "320 w 18th st").
    street = re.sub(r"^(\d+)([nsew])\b", r"\1 \2", street)
    street = re.sub(r"[^a-z0-9 ]+", " ", street)
    words = [_STREET_ABBR.get(w, w) for w in street.split()]
    # Handle leading directional before house number ("W 800 Fifth Avenue" -> number="800", street="w 5th ave").
    if len(words) >= 2 and words[0] in ("n", "s", "e", "w") and words[1].isdigit():
        number = words[1]
        words = [words[0], *words[2:]]
    elif words and words[0].isdigit():
        number = words[0]
        words = words[1:]
    else:
        number = ""
    return number, " ".join(words), zip5


def _probe_states(probe: dict) -> set[str]:
    states: set[str] = set()
    if probe.get("license_state"):
        st = probe["license_state"].strip().upper()
        if len(st) == 2:
            states.add(st)
    for a in probe.get("addresses") or []:
        for m in re.findall(r"(?:,|\s)([A-Z]{2})\s+\d{4,9}\b", a):
            states.add(m)
    return states


def _specialty_mismatch(probe_names: list[str], h_norm_name: str) -> bool:
    """True when the file clearly names a rehab/behavioral/specialty/ASC facility, but the CMS hospital does not."""
    if not probe_names or _SPECIALTY_FACILITY.search(h_norm_name):
        return False
    primary = [n for n in probe_names[:2] if n]
    return bool(primary) and all(_SPECIALTY_FACILITY.search(n) for n in primary)


def match_mrf(probe: dict, hospitals: list[dict]) -> list[tuple[str, str, float]]:
    """Return [(ccn, method, score)] for the metro hospitals an MRF covers."""
    matches = {}
    primary_names = [n for n in (probe.get("hospital_name"), probe.get("location_name")) if n]
    all_names = [n for n in (probe.get("hospital_name"), *(probe.get("locations") or []), probe.get("location_name")) if n]
    probe_words = {w for n in all_names for w in normalize_name(n).split() if len(w) > 2}
    states = _probe_states(probe)
    # Some files put multiple addresses in one string separated by newlines; split those out first.
    raw = [part.strip() for a in (probe.get("addresses") or []) for part in a.splitlines() if part.strip()]
    # Some files split one address across entries ("6535 Nemours Parkway", "Orlando, FL 32827"): try neighbours joined too.
    for addr in [*raw, *(f"{a}, {b}" for a, b in zip(raw, raw[1:]))]:
        number, street, zip5 = parse_address(addr)
        core_street = _strip_street_suffix(street)
        for h in hospitals:
            if _specialty_mismatch(primary_names, h["norm_name"]):
                continue
            same_town = bool(number and number == h["number"] and h.get("city") and h["city"].lower() in addr.lower())
            same_state_exact_street = bool(
                number and number == h["number"] and core_street and core_street == _strip_street_suffix(h["street"])
                and states and h["state"].upper() in states
            )
            loose = not zip5 or h["zip5"] != zip5   # no ZIP in the file's address, or a ZIP that differs from CMS's
            if loose and not (same_town or same_state_exact_street):
                continue  # the street number and the city (or exact same-state street) must agree
            if number and h["number"] and number != h["number"]:
                continue  # same street, different building
            score = fuzz.token_set_ratio(street, h["street"])
            # Same house number + same city + same core street name (ignoring St vs Ave / Rd vs Pkwy) when ZIP differs.
            if (same_town or same_state_exact_street) and core_street and core_street == _strip_street_suffix(h["street"]):
                score = max(score, 95)
            shares_word = bool(probe_words & set(h["norm_name"].split()))
            # When ZIP is missing/truncated (e.g. "NY 1177"), an exact same-town street match handles renamed hospitals;
            # when two different 5-digit ZIPs conflict, still require a shared name word so co-located hospitals don't cross-match.
            if loose and not shares_word and not (not zip5 and same_town and score >= 95):
                continue
            if zip5 and h["zip5"] != zip5 and score < (80 if (same_town and shares_word) else 90):
                continue  # the file's ZIP differs from CMS's (one of them is wrong): require a close street
            if number and number == h["number"]:
                score = max(score, 95)
            if score >= STREET_THRESHOLD and score > matches.get(h["ccn"], ("", 0))[1]:
                matches[h["ccn"]] = ("address", score)
    # Some health systems (e.g. UCI Health) put their system HQ's street address in every satellite hospital's MRF header,
    # causing address matching to attribute satellite files to the flagship hospital instead of the named satellite.
    if len(matches) == 1 and states and probe.get("hospital_name"):
        matched_ccn = next(iter(matches))
        h_by_ccn = {h["ccn"]: h for h in hospitals}
        matched_h = h_by_ccn.get(matched_ccn)
        norm_hdr = normalize_name(probe["hospital_name"])
        norm_loc = normalize_name(probe.get("location_name") or "") or norm_hdr
        # Only override an address match when BOTH hospital_name and location_name point to the same different hospital
        # (and neither already names the address-matched hospital or its city).
        if (
            matched_h and norm_hdr and fuzz.ratio(norm_hdr, matched_h["norm_name"]) < 75
            and fuzz.ratio(norm_loc, matched_h["norm_name"]) < 75
            and (not matched_h.get("city") or matched_h["city"].lower() not in (probe["hospital_name"] + " " + (probe.get("location_name") or "")).lower())
        ):
            exact_named = [
                h["ccn"] for h in hospitals
                if h["ccn"] != matched_ccn and h["state"].upper() in states
                and not _specialty_mismatch(primary_names, h["norm_name"])
                and len(h["norm_name"].split()) >= 2 and h["norm_name"] not in _GENERIC_NAMES
                and fuzz.ratio(norm_hdr, h["norm_name"]) >= 96
                and fuzz.ratio(norm_loc, h["norm_name"]) >= 96
            ]
            if len(exact_named) == 1:
                matches = {exact_named[0]: ("name", 100.0)}
    if len(matches) > 1:
        # A file named for one hospital (Nicklaus Children's) lists the addresses of its satellites inside other hospitals
        # (Broward Health Medical Center): those hospitals have their own files.
        own = {h["ccn"] for h in hospitals
               if probe.get("hospital_name") and fuzz.token_set_ratio(normalize_name(probe["hospital_name"]), h["norm_name"]) >= 90}
        if own & matches.keys():
            named = {h["ccn"]: h["norm_name"] for h in hospitals}
            matches = {c: m for c, m in matches.items() if c in own or probe_words & set(named[c].split())}
    if not matches:
        # The file's address didn't match (CMS addresses can be stale) or is missing: fall back to a
        # strict name match, limited to the file's ZIP codes, or to its license state if it has none.
        zips = {parse_address(a)[2] for a in raw} - {""}
        for h in hospitals:
            if _specialty_mismatch(primary_names, h["norm_name"]):
                continue
            if zips and h["zip5"] not in zips:
                continue
            if not zips and probe.get("license_state") and probe["license_state"].upper() != h["state"].upper():
                continue
            # Within a ZIP, a subset match ("Valley West" in "NM Valley West Hospital") is safe enough.
            scorer = fuzz.token_set_ratio if zips else fuzz.token_sort_ratio
            score = max((scorer(normalize_name(n), h["norm_name"]) for n in all_names), default=0)
            if score >= NAME_THRESHOLD:
                matches[h["ccn"]] = ("name", score)
    if not matches and raw:
        # Cross-ZIP same-state fallback for hospitals that moved campuses, use a PO Box ZIP in CMS, or publish their
        # system's HQ address in the MRF header: require an exact full-name match (token_sort_ratio >= 94) in the same
        # state, plus either the same city or a distinctive multi-word name unique within the state.
        addr_blob = " ".join(raw).lower()
        norm_probe_names = [normalize_name(n) for n in all_names if normalize_name(n)]
        candidates = []
        for h in hospitals:
            if _specialty_mismatch(primary_names, h["norm_name"]):
                continue
            if not states or h["state"].upper() not in states:
                continue
            score = max((fuzz.token_sort_ratio(pn, h["norm_name"]) for pn in norm_probe_names), default=0)
            if score < 94:
                continue
            same_city = bool(h.get("city") and len(h["city"]) >= 3 and h["city"].lower() in addr_blob)
            distinctive = len(h["norm_name"].split()) >= 2 and h["norm_name"] not in _GENERIC_NAMES
            if same_city or distinctive:
                candidates.append((h["ccn"], score))
        if len(candidates) == 1:
            ccn, score = candidates[0]
            matches[ccn] = ("name", score)
    return [(ccn, method, round(score, 1)) for ccn, (method, score) in matches.items()]


# --- step -----------------------------------------------------------------------

FILE_LINK = re.compile(r"""href=["']([^"']*?(?:standard[-_ ]?charges?|machine[-_ ]readable|chargemaster|price[-_ ]?list|\d{9}_)[^"']*?\.(?:csv|json|zip))["']""", re.I)


BLOCKED_PAGES: dict[str, str] = {}   # pages that answered with a bot check, for the report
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
                "wsimg.com", "blob.core.windows.net", "optimizely.com", "sharepoint.com", "amazonaws.com", "zixcentral.com",
                "panaceainc.com", "hospitalpriceindex.com", "hospitalportal.net", "revenuemasters.com", "yourcareeverywhere.com",
                "claraprice.net", "hyvehealthcare.com", "eskycity.net", "core.secure.ehc.com",
                "craneware.com", "cdmpricing.com", "hospitalpricetransparencyfiles.com", "pricetransparency.healthcare", "slicedhealth.io")
_FILE = re.compile(r"\.(?:csv|json|zip)(?:\?|#|$)|/MRFDownload/|/charges/mrf(?:\?|#|$)|HospitalPriceDisclosure\.com/download\.aspx\?", re.I)
_MRF_HINT = re.compile(r"standard[-_ ]?charge|charge[-_ ]?master|mrf|machine|price|pricing|\d{9}", re.I)
_NOT_MRF = re.compile(r"shoppable|drg|average|estimat|financial|policy|brochure|sample|template|dictionary|config\.json", re.I)
_WEB_APP_DATA = re.compile(r"/_next/data/|/page-data/|/wp-json/|\.model\.json(?:\?|#|$)", re.I)   # a site's own page data (Next.js, Gatsby, Adobe AEM), not a price file
_PRICE_PAGE = re.compile(r"price|pricing|transparen|standard[-_ ]?charges|machine[-_ ]?readable|charge[-_ ]?master|chargemaster|cost", re.I)


_CRANEWARE_PORTAL = re.compile(r"cdmpricing\.com/([0-9a-f]{32})", re.I)
_HPD_DEFAULT = re.compile(r"https?://(?:www\.)?hospitalpricedisclosure\.com/default\.aspx\?(pi=[^\"'\s&<>]+)", re.I)
_URLDEFENSE_V3 = re.compile(r"urldefense\.com/v3/__(https?:[^_]+?)__;", re.I)
_PARA_REPORT = re.compile(r"para-hcfs\.com/PTT/FinalLinks/Reports\.aspx\?dbName=", re.I)


def unwrap_link(url: str) -> str:
    """Email-security and tracking wrappers (zixcentral, safelinks, Proofpoint urldefense) carry the real address."""
    if m := _URLDEFENSE_V3.search(url):
        return re.sub(r"^(https?):/([^/])", r"\1://\2", m.group(1))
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
    if page in seen or not re.match(r"^https?://", page, re.I):   # a link we couldn't resolve: skip it, never crash the run
        return []
    seen.add(page)
    try:
        resp = await client.get(page, headers={"User-Agent": USER_AGENT})
    except (httpx.HTTPError, ValueError):   # httpx's cookie jar raises ValueError for some malformed URLs
        return []
    html, base = resp.text, str(resp.url)
    hrefs = [unwrap_link(normalize_url(h, base)) for h in dict.fromkeys(re.findall(r"(?:href|src|data-href|data-url)=[\"']([^\"'#]+)", html, re.I))]
    hrefs += [u for u in dict.fromkeys(re.findall(r"https?:[^\"'\s<>)\\]+", html)) if u not in hrefs]
    files = [u for u in hrefs if _PARA_REPORT.search(u)]
    files += [f"https://apim.services.craneware.com/api-pricing-transparency/api/public/{cid}/charges/mrf"
              for cid in dict.fromkeys(_CRANEWARE_PORTAL.findall(html + " " + base))]
    files += [f"https://hospitalpricedisclosure.com/download.aspx?{pi}"
              for pi in dict.fromkeys(_HPD_DEFAULT.findall(html))]
    files += [u for u in hrefs if _FILE.search(u) and not _WEB_APP_DATA.search(u) and not _NOT_MRF.search(u.rsplit("/", 1)[-1])
             and (_MRF_HINT.search(u.rsplit("/", 1)[-1]) or any(v in u for v in VENDOR_HOSTS))]
    files += await para_files(client, html)
    if not files and render.available():
        # Nothing in the page as served: let its scripts run (headless browser). A challenge page is reported, never worked around.
        html2, base2, requested, blocked = await render.render(page)
        if blocked:
            BLOCKED_PAGES[page] = "bot check or access denied"
        else:
            more = [unwrap_link(normalize_url(h, base2)) for h in dict.fromkeys(re.findall(r"(?:href|src|data-href|data-url)=[\"']([^\"'#]+)", html2, re.I))]
            hrefs += [u for u in dict.fromkeys(more + requested) if u not in hrefs]
            files += [u for u in hrefs if _PARA_REPORT.search(u)]
            files += [f"https://apim.services.craneware.com/api-pricing-transparency/api/public/{cid}/charges/mrf"
                      for cid in dict.fromkeys(_CRANEWARE_PORTAL.findall(html2 + " " + base2 + " " + " ".join(requested)))]
            files += [f"https://hospitalpricedisclosure.com/download.aspx?{pi}"
                      for pi in dict.fromkeys(_HPD_DEFAULT.findall(html2))]
            files += [u for u in hrefs if _FILE.search(u) and not _WEB_APP_DATA.search(u) and not _NOT_MRF.search(u.rsplit("/", 1)[-1])
                      and (_MRF_HINT.search(u.rsplit("/", 1)[-1]) or any(v in u for v in VENDOR_HOSTS))]
            files += await para_files(client, html2)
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
                    "source_page_url": normalize_url(rec["source-page-url"], hpt_url) if rec.get("source-page-url") else "",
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
    for ccn, name, address, state, zip_, city in duckdb.connect().execute(
            f"select ccn, name, address, state, zip, city from '{staged / 'hospitals.parquet'}'").fetchall():
        number, street, _ = parse_address(address)
        hospitals.append({"ccn": ccn, "state": state, "zip5": zip_[:5], "number": number, "street": street, "city": city or "",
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
    # The earlier listing can come from any region (a system's cms-hpt.txt lists every state's hospitals), and is matched to
    # this region's hospitals again below.
    failed = [d["domain"] for d in domains if not d["hpt_url"]]
    carried: list[dict] = []
    previous = sorted(paths.STAGED.glob("*/mrf_listing.parquet"))
    if failed and previous:
        res = con.execute(f"select * from read_parquet({[str(p) for p in previous]}, union_by_name = true) "
                          f"where domain in ({','.join('?' * len(failed))}) and http_status = 200", failed)
        names = [c[0] for c in res.description]
        seen_urls: set[str] = set()
        for r in res.fetchall():
            d = dict(zip(names, r))
            if d["mrf_url"] not in seen_urls:
                seen_urls.add(d["mrf_url"])
                carried.append(d)
        for dom in sorted({r['domain'] for r in carried}):
            print(f"  (kept {sum(1 for r in carried if r['domain'] == dom)} files of {dom} from an earlier run: its cms-hpt.txt could not be fetched)")
    listings = listings + [c | {"carried": True} for c in carried]
    carried = []
    # A file that did not answer this time (a timeout, a dropped connection) keeps what it showed the last time it did.
    down = {x["mrf_url"] for x in listings if x.get("http_status") != 200 and not x.get("carried")}
    if down and previous:
        res = con.execute(f"select * from read_parquet({[str(p) for p in previous]}, union_by_name = true) "
                          f"where http_status = 200 and mrf_url in ({','.join('?' * len(down))})", sorted(down))
        names = [c[0] for c in res.description]
        earlier = {}
        for r in res.fetchall():
            d = dict(zip(names, r))
            earlier.setdefault(d["mrf_url"], d)
        kept = 0
        for i, x in enumerate(listings):
            if x["mrf_url"] in earlier and x.get("http_status") != 200 and not x.get("carried"):
                listings[i] = earlier[x["mrf_url"]] | {"carried": True, "location_name": x.get("location_name") or earlier[x["mrf_url"]].get("location_name")}
                kept += 1
        if kept:
            print(f"  (kept {kept} files that did not answer this time, as last seen)")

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
        "select count(distinct ccn) filter (where http_status = 200 and ccn in (select ccn from hospitals)), (select count(*) from hospitals) from mrf"
    ).fetchone()
    print(f"hospitals with a reachable price file: {covered}/{total}  -> {dest}")
    print("\nhospitals without one:")
    for name, city in con.execute(
        "select name, city from hospitals where ccn not in "
        "(select ccn from mrf where http_status = 200 and ccn is not null) order by name"
    ).fetchall():
        print(f"  {name} ({city})")
