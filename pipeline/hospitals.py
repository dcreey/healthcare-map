"""Step 1: fetch and geocode CMS Hospital General Information."""

import csv
import io
import time
import zipfile
from pathlib import Path

import duckdb
import httpx

from . import files, paths
from .metro import Metro

CMS_DATASET = "https://data.cms.gov/provider-data/api/1/metastore/schemas/dataset/items/xubh-q36u"
CENSUS_BATCH = "https://geocoding.geo.census.gov/geocoder/locations/addressbatch"
CENSUS_BATCH_LIMIT = 5000  # Census caps batch geocoding at 10,000 rows per request
ZCTA_GAZETTEER = "https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2024_Gazetteer/2024_Gaz_zcta_national.zip"
NOMINATIM = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "medical-cost-map/0.1 (public price transparency research)"


def fetch_zcta_gazetteer(client: httpx.Client | None = None) -> Path:
    cached = paths.ensure(paths.RAW / "census") / "zcta_gazetteer.txt"
    if not cached.exists():
        resp = (client.get(ZCTA_GAZETTEER, timeout=120) if client is not None
                else httpx.get(ZCTA_GAZETTEER, follow_redirects=True, timeout=120)).raise_for_status()
        with zipfile.ZipFile(io.BytesIO(resp.content)) as z:
            files.write_bytes(cached, z.read(next(n for n in z.namelist() if n.endswith(".txt"))))
    return cached


def fetch_cms_list(client: httpx.Client) -> str:
    meta = client.get(CMS_DATASET).raise_for_status().json()
    dest = paths.ensure(paths.RAW / "cms") / f"hospital_general_information_{meta['modified']}.csv"
    if not dest.exists():
        files.write_bytes(dest, client.get(meta["distribution"][0]["downloadURL"]).raise_for_status().content)
    return str(dest)


def geocode(client: httpx.Client, rows: list[tuple], chunk_size: int = CENSUS_BATCH_LIMIT) -> dict[str, tuple[float, float]]:
    out: dict[str, tuple[float, float]] = {}
    for start in range(0, len(rows), chunk_size):
        batch = rows[start : start + chunk_size]
        if not batch:
            continue
        buf = io.StringIO()
        csv.writer(buf).writerows(batch)
        resp = client.post(
            CENSUS_BATCH,
            data={"benchmark": "Public_AR_Current"},
            files={"addressFile": ("addresses.csv", buf.getvalue(), "text/csv")},
            timeout=300,
        ).raise_for_status()
        for rec in csv.reader(io.StringIO(resp.text)):
            if len(rec) > 5 and rec[2] == "Match":
                lon, lat = rec[5].split(",")
                out[rec[0]] = (float(lat), float(lon))
    return out


_osm_blocked = False
_zcta_centroids: dict[str, tuple[float, float]] | None = None


def zcta_centroids(client: httpx.Client) -> dict[str, tuple[float, float]]:
    global _zcta_centroids
    if _zcta_centroids is not None:
        return _zcta_centroids
    out: dict[str, tuple[float, float]] = {}
    with fetch_zcta_gazetteer(client).open(encoding="utf-8", errors="replace") as f:
        hdr = [h.strip() for h in f.readline().split("\t")]
        i_geoid, i_lat, i_lon = hdr.index("GEOID"), hdr.index("INTPTLAT"), hdr.index("INTPTLONG")
        for line in f:
            parts = line.split("\t")
            if len(parts) > max(i_geoid, i_lat, i_lon):
                try:
                    out[parts[i_geoid].strip()[:5]] = (float(parts[i_lat].strip()), float(parts[i_lon].strip()))
                except ValueError:
                    pass
    _zcta_centroids = out
    return out


def geocode_osm(client: httpx.Client, name: str, address: str, city: str, state: str, zip_: str) -> tuple[float, float] | None:
    global _osm_blocked
    if _osm_blocked:
        return None
    for q in (f"{address}, {city}, {state} {zip_}", f"{name}, {city}, {state}"):
        time.sleep(1.2)
        try:
            resp = client.get(NOMINATIM, params={"q": q, "format": "json", "limit": 1, "countrycodes": "us"},
                              headers={"User-Agent": USER_AGENT})
        except httpx.HTTPError:
            return None
        if resp.status_code in (429, 629):
            _osm_blocked = True
            return None
        if resp.status_code == 200 and (hits := resp.json()):
            return float(hits[0]["lat"]), float(hits[0]["lon"])
    return None


def run(metro: Metro) -> None:
    with httpx.Client(follow_redirects=True, timeout=60) as client:
        src = fetch_cms_list(client)
        con = duckdb.connect()
        con.execute(
            """
            create table h as
            select
                "Facility ID"           as ccn,
                "Facility Name"         as name,
                "Address"               as address,
                "City/Town"             as city,
                "State"                 as state,
                "ZIP Code"              as zip,
                "County/Parish"         as county,
                "Telephone Number"      as phone,
                "Hospital Type"         as hospital_type,
                "Hospital Ownership"    as ownership,
                "Emergency Services" = 'Yes' as emergency,
                try_cast("Hospital overall rating" as int) as cms_star_rating
            from read_csv(?, all_varchar = true)
            where "Hospital Type" in (select unnest(?))
              and (State || '|' || replace("County/Parish", ' ', '') in (select unnest(?))
                   or State || '|*' in (select unnest(?)))  -- "*" = every county in the state
            """,
            [src, metro.hospital_types, *[[f"{s}|{c}" for s, c in metro.county_pairs()]] * 2],
        )
        # Hospitals CMS's general list leaves out (rehabilitation hospitals) but whose price files we have.
        for x in metro.extra_hospitals:
            con.execute("insert into h values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        [x["id"], x["name"], x["address"], x["city"], x["state"], x["zip"], x.get("county", ""),
                         x.get("phone", ""), x["type"], x.get("ownership", ""), bool(x.get("emergency")), None])
        all_rows = con.execute("select ccn, name, address, city, state, zip from h").fetchall()
        coords = geocode(client, [(ccn, addr, city, st, z) for ccn, _, addr, city, st, z in all_rows]) | metro.coordinates
        unresolved = [r for r in all_rows if r[0] not in coords]
        if unresolved:
            zips = zcta_centroids(client)
            for ccn, name, address, city, state, zip_ in unresolved:
                hit = geocode_osm(client, name, address, city, state, zip_) or zips.get(str(zip_ or "")[:5])
                if hit:
                    coords[ccn] = hit

    con.execute("create table g (ccn varchar, lat double, lon double)")
    con.executemany("insert into g values (?, ?, ?)", [(k, *v) for k, v in coords.items()])
    dest = paths.ensure(paths.STAGED / metro.id) / "hospitals.parquet"
    con.execute(
        f"copy (select h.*, g.lat, g.lon from h left join g using (ccn) order by ccn) to '{dest}' (format parquet)"
    )
    n, missing = con.execute(
        "select count(*), count(*) filter (where g.ccn is null) from h left join g using (ccn)"
    ).fetchone()
    print(f"hospitals: {n} in {metro.name} metro, {n - missing} geocoded -> {dest}")
    if missing:
        for (name,) in con.execute("select name from h anti join g using (ccn)").fetchall():
            print(f"  not geocoded: {name}")
