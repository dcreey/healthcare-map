"""Hospital quality signals, national (not metro-specific).

CMS Care Compare overall star rating is already pulled per metro in hospitals.py
(Hospital General Information's "Hospital overall rating" column). This module adds:

- HCAHPS summary star rating (patient experience), measure H_STAR_RATING.
- PSI-90: CMS's patient-safety composite (measure PSI_90), applies to nearly every hospital.
- Hip/knee replacement complication rate (measure COMP_HIP_KNEE), procedure-specific.

Both come from CMS Provider Data Catalog datasets ("Patient survey (HCAHPS) - Hospital",
"Complications and Deaths - Hospital"): U.S. government work, public domain. See
docs/data-licensing.md. Unlike Leapfrog's Hospital Safety Grade, nothing here needs a license.

Output: staged/_national/quality.parquet (the build step joins by CCN).
"""

import duckdb
import httpx

from . import files, paths

HCAHPS_META = "https://data.cms.gov/provider-data/api/1/metastore/schemas/dataset/items/dgck-syfz"
COMPLICATIONS_META = "https://data.cms.gov/provider-data/api/1/metastore/schemas/dataset/items/ynj2-r877"


def _fetch(client: httpx.Client, meta_url: str, name: str) -> str:
    """Download a Provider Data Catalog CSV, cached by its dataset's modified date."""
    meta = client.get(meta_url).raise_for_status().json()
    dest = paths.ensure(paths.RAW / "cms") / f"{name}_{meta['modified']}.csv"
    if not dest.exists():
        url = meta["distribution"][0]["downloadURL"]
        files.write_bytes(dest, client.get(url, timeout=120).raise_for_status().content)   # atomic: never a half-written cache
    return str(dest)


def run() -> None:
    with httpx.Client(follow_redirects=True, timeout=60) as client:
        hcahps = _fetch(client, HCAHPS_META, "hcahps")
        complications = _fetch(client, COMPLICATIONS_META, "complications")

    dest = paths.ensure(paths.NATIONAL) / "quality.parquet"
    duckdb.execute(f"""
        copy (
          with hcahps as (
            select "Facility ID" as ccn, try_cast("Patient Survey Star Rating" as int) as hcahps_star
            from read_csv('{hcahps}', all_varchar = true)
            where "HCAHPS Measure ID" = 'H_STAR_RATING'
          ),
          -- "Better/Worse/No Different Than the National Rate" -> a compact code the site can localize.
          comp_raw as (
            select "Facility ID" as ccn, "Measure ID" as measure, try_cast("Score" as double) as score,
                   case when "Compared to National" like 'Better%' then 'better'
                        when "Compared to National" like 'Worse%' then 'worse'
                        when "Compared to National" like 'No Different%' then 'same'
                        else null end as compare
            from read_csv('{complications}', all_varchar = true)
            where "Measure ID" in ('PSI_90', 'COMP_HIP_KNEE')
          ),
          comp as (
            select ccn,
                   max(score) filter (measure = 'PSI_90') as psi90_score,
                   max(compare) filter (measure = 'PSI_90') as psi90_compare,
                   max(score) filter (measure = 'COMP_HIP_KNEE') as hipknee_score,
                   max(compare) filter (measure = 'COMP_HIP_KNEE') as hipknee_compare
            from comp_raw group by all
          )
          select coalesce(h.ccn, c.ccn) as ccn, h.hcahps_star,
                 c.psi90_score, c.psi90_compare, c.hipknee_score, c.hipknee_compare
          from hcahps h full join comp c using (ccn)
        ) to '{dest}' (format parquet)""")
    n = duckdb.execute(f"select count(*) from '{dest}'").fetchone()[0]
    print(f"quality: {n:,} hospitals (HCAHPS + complications) -> {dest}")
