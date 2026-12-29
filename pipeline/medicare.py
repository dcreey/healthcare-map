"""Medicare benchmark: what Medicare actually paid each hospital, per inpatient DRG.

Source: CMS "Medicare Inpatient Hospitals - by Provider and Service" (public, per CCN x MS-DRG,
DRGs with 11+ discharges). Avg_Tot_Pymt_Amt is Medicare's payment plus the patient's cost
sharing, i.e. the full allowed amount, which is the fair comparison to a negotiated rate.

Output: staged/_national/medicare_inpatient.parquet (national; the build step joins by CCN).
"""

import duckdb
import httpx

from . import files, paths
from .metro import Metro

CATALOG = "https://data.cms.gov/data.json"
DATASET_TITLE = "Medicare Inpatient Hospitals - by Provider and Service"


def latest_csv(client: httpx.Client) -> tuple[str, str]:
    """Return (download URL, data year) of the newest yearly CSV in the CMS catalog."""
    catalog = client.get(CATALOG, timeout=120).raise_for_status().json()
    ds = next(d for d in catalog["dataset"] if d["title"] == DATASET_TITLE)
    csvs = [x for x in ds["distribution"] if x.get("mediaType") == "text/csv" and x.get("downloadURL")]
    newest = max(csvs, key=lambda x: x.get("temporal", ""))
    return newest["downloadURL"], newest.get("temporal", "")[:4]


def run(metro: Metro | None = None) -> None:
    with httpx.Client(follow_redirects=True, timeout=300) as client:
        url, year = latest_csv(client)
        raw = paths.ensure(paths.RAW / "cms") / f"medicare_inpatient_{year}.csv"
        if not raw.exists():
            with client.stream("GET", url) as resp, files.atomic_open(raw) as f:   # never a half-written cache
                resp.raise_for_status()
                for chunk in resp.iter_bytes(1 << 20):
                    f.write(chunk)
    dest = paths.ensure(paths.NATIONAL) / "medicare_inpatient.parquet"
    duckdb.execute(f"""
        copy (
          select Rndrng_Prvdr_CCN as ccn, lpad(DRG_Cd, 3, '0') as drg, DRG_Desc as description,
                 Tot_Dschrgs::int as discharges,
                 Avg_Submtd_Cvrd_Chrg::double as avg_charge,
                 Avg_Tot_Pymt_Amt::double as avg_total_payment,
                 Avg_Mdcr_Pymt_Amt::double as avg_medicare_payment,
                 '{year}' as data_year
          from read_csv('{raw}', all_varchar = true)
        ) to '{dest}' (format parquet)""")
    n, hosp = duckdb.execute(f"select count(*), count(distinct ccn) from '{dest}'").fetchone()
    print(f"medicare: {n:,} hospital x DRG rows for {hosp:,} hospitals ({year} data) -> {dest}")
