"""Estimate raw and Parquet storage per state and for the whole US.

Sample: every price file seen by discovery (including other states' files from
multi-state systems' cms-hpt.txt), matched by address to the national CMS list
so each file gets a hospital type. Ratios come from files actually ingested:
  download -> payload (unzipped)    for gzip/zip containers
  payload  -> Parquet               by format (csv/json)
Mean size per hospital type x hospital count per state = the estimate.
"""

import json
from pathlib import Path

import duckdb

from . import paths
from .discover import match_mrf, normalize_name, parse_address
from .hospitals import fetch_cms_list
from .metro import Metro

import httpx

# Federal hospitals are exempt from the price transparency rule.
EXCLUDED_TYPES = ("Acute Care - Veterans Administration", "Acute Care - Department of Defense")


def run(metro: Metro) -> None:
    con = duckdb.connect()
    with httpx.Client(follow_redirects=True, timeout=60) as client:
        src = fetch_cms_list(client)
    con.execute(f"""
        create table us as select "Facility ID" as ccn, "Facility Name" as name, "Address" as address,
               "State" as state, "ZIP Code" as zip, "Hospital Type" as hospital_type
        from read_csv('{src}', all_varchar = true)
        where "Hospital Type" not in {EXCLUDED_TYPES}""")
    hospitals = [
        {"ccn": ccn, "state": st, "zip5": z[:5], "number": parse_address(a)[0], "street": parse_address(a)[1],
         "norm_name": normalize_name(n)}
        for ccn, n, a, st, z in con.execute("select ccn, name, address, state, zip from us").fetchall()
    ]

    # Ratios from ingested files.
    metas = [json.loads(p.read_text()) for p in Path(paths.STAGED).glob("*/charges/*.meta.json")]
    metas = [m for m in metas if not m.get("error") and m.get("payload_bytes")]
    con.execute("create table ingested (format varchar, download_bytes bigint, payload_bytes bigint, parquet_bytes bigint, rows bigint)")
    con.executemany("insert into ingested values (?, ?, ?, ?, ?)",
                    [(m["format"], m["download_bytes"], m["payload_bytes"], m["parquet_bytes"], m["rows"]) for m in metas])
    unzip_ratio = con.execute(
        "select sum(payload_bytes) / sum(download_bytes) from ingested where payload_bytes > download_bytes * 1.5"
    ).fetchone()[0] or 8.0
    pq_ratio = dict(con.execute(
        "select format, sum(parquet_bytes) / sum(payload_bytes) from ingested group by 1").fetchall())

    # Sample: every listed file with a known size, matched nationally.
    listing = con.execute(f"""
        select distinct on (mrf_url) mrf_url, content_length, container, format, hospital_name, addresses,
               license_state, locations
        from read_parquet('{paths.STAGED}/*/mrf_listing.parquet')
        where http_status = 200 and content_length > 0 and format in ('csv', 'json')""").fetchall()
    rows = []
    for url, length, container, fmt, name, addresses, lstate, locations in listing:
        probe = {"hospital_name": name, "addresses": addresses, "license_state": lstate, "locations": locations}
        ccns = [ccn for ccn, _, _ in match_mrf(probe, hospitals)]
        if not ccns:
            continue
        payload = length * (unzip_ratio if container in ("gzip", "zip") else 1)
        parquet = payload * pq_ratio.get(fmt, min(pq_ratio.values(), default=0.03))
        for ccn in ccns:  # a file covering several hospitals is split evenly between them
            rows.append((ccn, payload / len(ccns), parquet / len(ccns)))
    con.execute("create table sample (ccn varchar, payload_bytes double, parquet_bytes double)")
    con.executemany("insert into sample values (?, ?, ?)", rows)

    con.execute("""
        create table per_type as
        select hospital_type, count(distinct s.ccn) as sampled,
               sum(payload_bytes) / count(distinct s.ccn) as raw_per_hospital,
               sum(parquet_bytes) / count(distinct s.ccn) as parquet_per_hospital
        from sample s join us using (ccn) group by 1""")
    # Types with no sample borrow the acute-care average.
    con.execute("""
        create table est as
        select us.state, count(*) as hospitals,
               sum(coalesce(t.raw_per_hospital, a.raw_per_hospital)) as raw_bytes,
               sum(coalesce(t.parquet_per_hospital, a.parquet_per_hospital)) as parquet_bytes
        from us left join per_type t using (hospital_type)
        cross join (select * from per_type where hospital_type = 'Acute Care Hospitals') a
        group by 1""")

    print(f"ratios: unzip x{unzip_ratio:.1f}; Parquet/raw " + ", ".join(f"{k} {v:.3f}" for k, v in pq_ratio.items()))
    print(f"sample: {len(listing)} files with known size, {con.execute('select count(distinct ccn) from sample').fetchone()[0]} hospitals matched nationally\n")
    print(con.sql("""select hospital_type, sampled, (select count(*) from us u where u.hospital_type = t.hospital_type) as us_hospitals,
                     round(raw_per_hospital / 1e6) as raw_mb_each, round(parquet_per_hospital / 1e6, 1) as parquet_mb_each
                     from per_type t order by us_hospitals desc"""))
    dest = paths.ensure(paths.OUT) / "size_estimate.csv"
    con.execute(f"""copy (select state, hospitals, round(raw_bytes / 1e9, 1) as raw_gb, round(parquet_bytes / 1e9, 2) as parquet_gb
                    from est order by raw_bytes desc) to '{dest}' (header)""")
    print(con.sql(f"select * from '{dest}'").show(max_rows=60) or "")
    print(con.sql("""select count(*) as states, sum(hospitals) as hospitals, round(sum(raw_bytes) / 1e12, 2) as raw_tb,
                     round(sum(parquet_bytes) / 1e9, 1) as parquet_gb from est"""))
    print(f"-> {dest}")
