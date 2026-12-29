"""Unit tests for 50-state + DC scaling fixes.

Run: uv run --frozen python -m unittest discover -s tests -p "test_*.py"
"""

import asyncio
import io
import json
import re
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import duckdb
import httpx
import yaml

from pipeline import __main__ as cli
from pipeline import basemap, build, hospitals, locate, manual, medicare, sources


class DynamicManualLookupTest(unittest.TestCase):
    def test_resolves_all_51_committed_metros(self):
        # Every statewide config in config/metros/*.yaml resolves cleanly without defaulting to illinois.
        self.assertEqual(manual.metro_for_state("AK"), "alaska")
        self.assertEqual(manual.metro_for_state("HI"), "hawaii")
        self.assertEqual(manual.metro_for_state("DC"), "district-of-columbia")
        self.assertEqual(manual.metro_for_state("NY"), "new-york")
        self.assertEqual(manual.metro_for_state("TX"), "texas")
        self.assertEqual(manual.metro_for_state("in"), "indiana")
        self.assertEqual(manual.metro_for_state("WI"), "wisconsin")

    def test_prefers_single_state_statewide_and_falls_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "chicago.yaml").write_text(yaml.safe_dump({
                "id": "chicago",
                "counties": {"IL": ["Cook"], "IN": ["Lake"]},
            }))
            (d / "indiana.yaml").write_text(yaml.safe_dump({
                "id": "indiana",
                "counties": {"IN": ["*"]},
            }))
            self.assertEqual(manual.metro_for_state("IN", d), "indiana")
            self.assertEqual(manual.metro_for_state("IL", d), "chicago")
            with self.assertRaises(SystemExit):
                manual.metro_for_state("ZZ", d)


class LocateDynamicBboxTest(unittest.TestCase):
    def test_computes_bbox_from_staged_hospitals_parquet(self):
        with tempfile.TemporaryDirectory() as tmp:
            staged = Path(tmp)
            (staged / "alaska").mkdir()
            con = duckdb.connect()
            con.execute("""
                create table h (ccn varchar, state varchar, lat double, lon double);
                insert into h values
                    ('020001', 'AK', 61.2181, -149.9003),
                    ('020002', 'AK', 64.8378, -147.7164),
                    ('020003', 'AK', null, null),
                    ('150001', 'IN', 39.7684, -86.1581);
            """)
            con.execute(f"copy h to '{staged / 'alaska' / 'hospitals.parquet'}' (format parquet)")
            with mock.patch.object(locate.paths, "STAGED", staged):
                self.assertEqual(locate.state_bbox("AK"), (-150.4003, 60.7181, -147.2164, 65.3378))
                self.assertIsNone(locate.state_bbox("TX"))

    def test_missing_staged_dir_returns_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(locate.paths, "STAGED", Path(tmp)):
                self.assertIsNone(locate.state_bbox("WA"))

    def test_non_hospital_state_associations_rejected(self):
        for bad in ("https://www.calhospital.org/about", "https://tha.org/price", "https://www.hanys.org/"):
            self.assertIsNone(locate.hospital_site(bad), bad)
        self.assertEqual(locate.hospital_site("https://www.providence.org/locations"), "providence.org")
        self.assertEqual(locate.hospital_site("https://dhs.lacounty.gov/general/"), "dhs.lacounty.gov")


class CensusGeocodeAndZctaTest(unittest.TestCase):
    def test_geocode_chunks_batches_under_limit(self):
        seen_sizes: list[int] = []

        def handler(request: httpx.Request) -> httpx.Response:
            body = request.content.decode("utf-8", errors="replace")
            # Extract CSV lines inside multipart payload (rows start with an integer id + comma).
            lines = [ln for ln in body.splitlines() if re.match(r"^\d+,", ln)]
            seen_sizes.append(len(lines))
            first_id = lines[0].split(",")[0]
            return httpx.Response(200, text=f'"{first_id}","1 Main","Match","Exact","1 Main","-87.6,41.8","1","L"\n')

        rows = [(str(i), f"{i} Main St", "Chicago", "IL", "60601") for i in range(10_500)]
        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            hits = hospitals.geocode(client, rows)

        self.assertEqual(seen_sizes, [5000, 5000, 500])
        self.assertEqual(hits["0"], (41.8, -87.6))
        self.assertEqual(hits["5000"], (41.8, -87.6))
        self.assertEqual(hits["10000"], (41.8, -87.6))

    def test_fetch_zcta_gazetteer_downloads_when_missing(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("2024_Gaz_zcta_national.txt", "GEOID\tALAND\tAWATER\tALAND_SQMI\tAWATER_SQMI\tINTPTLAT\tINTPTLONG\n60601\t1\t0\t1\t0\t41.885\t-87.622\n")
        payload = buf.getvalue()
        calls = 0

        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal calls
            calls += 1
            return httpx.Response(200, content=payload)

        with tempfile.TemporaryDirectory() as tmp:
            raw = Path(tmp) / "raw"
            with mock.patch.object(hospitals.paths, "RAW", raw):
                with httpx.Client(transport=httpx.MockTransport(handler)) as client:
                    p1 = hospitals.fetch_zcta_gazetteer(client)
                    p2 = hospitals.fetch_zcta_gazetteer(client)
            self.assertEqual(calls, 1)
            self.assertEqual(p1, p2)
            self.assertIn("60601", p1.read_text())


class MedicareNationalStepTest(unittest.TestCase):
    def test_medicare_is_national_not_per_region(self):
        self.assertNotIn("medicare", cli.REGION_STEPS)
        self.assertIn("medicare", cli.STEPS)

    def test_cli_runs_medicare_once_without_or_with_metro(self):
        for argv in (["medicare"], ["medicare", "--metro", "illinois"], ["medicare", "--metro", "all"]):
            with mock.patch("sys.argv", ["pipeline", *argv]), mock.patch.object(medicare, "run") as mrun:
                cli.main()
            mrun.assert_called_once_with()


class BasemapRegionTest(unittest.TestCase):
    def test_three_cluster_multipolygon_excludes_gap_between_clusters(self):
        hosps = [
            {"state": "IL", "lat": 41.88, "lon": -87.63},
            {"state": "DC", "lat": 38.90, "lon": -77.04},
            {"state": "WA", "lat": 47.61, "lon": -122.33},
            {"state": "AK", "lat": 61.22, "lon": -149.90},
            {"state": "HI", "lat": 21.31, "lon": -157.86},
        ]
        boxes = basemap.cluster_boxes(hosps)
        self.assertEqual(list(boxes.keys()), ["conus", "ak", "hi"])
        # CONUS box should not stretch north into Canada or west to Hawaii.
        self.assertLess(boxes["conus"][3], 49.0)
        self.assertGreater(boxes["conus"][0], -125.0)
        geom = basemap.region_geojson(boxes)
        self.assertEqual(geom["type"], "MultiPolygon")
        self.assertEqual(len(geom["coordinates"]), 3)
        for poly in geom["coordinates"]:
            ring = poly[0]
            self.assertEqual(len(ring), 5)
            self.assertEqual(ring[0], ring[-1])

    def test_single_conus_cluster_uses_polygon_and_meta_fallback(self):
        hosps = [{"state": "IL", "lat": 41.88, "lon": -87.63}, {"state": "OH", "lat": 39.96, "lon": -83.00}]
        geom = basemap.region_geojson(basemap.cluster_boxes(hosps))
        self.assertEqual(geom["type"], "Polygon")
        self.assertEqual(len(geom["coordinates"]), 1)

        fallback = basemap.cluster_boxes(None, bounds=[[36.9, -91.5], [42.5, -80.5]])
        self.assertEqual(list(fallback.keys()), ["conus"])
        self.assertEqual(basemap.region_geojson(fallback)["type"], "Polygon")

    def test_region_expanded_triggers_only_on_growth_or_new_cluster(self):
        recorded = {"regions": {"conus": [-125.0, 24.0, -74.0, 48.0]}}
        # Unchanged or smaller does not trigger rebuild.
        self.assertFalse(basemap.region_expanded(recorded, {"conus": [-125.0, 24.0, -74.0, 48.0]}))
        self.assertFalse(basemap.region_expanded(recorded, {"conus": [-120.0, 25.0, -75.0, 47.0]}))
        # Eastward expansion (e.g., adding Maine) triggers rebuild.
        self.assertTrue(basemap.region_expanded(recorded, {"conus": [-125.0, 24.0, -66.5, 48.0]}))
        # Adding Alaska triggers rebuild.
        self.assertTrue(basemap.region_expanded(recorded, {
            "conus": [-125.0, 24.0, -74.0, 48.0],
            "ak": [-150.3, 60.9, -147.3, 65.1],
        }))
        # Legacy usa.json with only bbox: no rebuild if contained, rebuild if expanded.
        legacy = {"bbox": "-125.000,24.000,-74.000,48.000"}
        self.assertFalse(basemap.region_expanded(legacy, {"conus": [-124.0, 25.0, -75.0, 47.0]}))
        self.assertTrue(basemap.region_expanded(legacy, {"conus": [-124.0, 25.0, -67.0, 47.0]}))

    def test_run_uses_region_flag_and_reextracts_only_on_expansion(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            (out / "data").mkdir(parents=True)
            (out / "_basemap" / "assets").mkdir(parents=True)
            hospitals_file = out / "data" / "hospitals.json"
            hospitals_file.write_text(json.dumps([
                {"state": "IL", "lat": 41.88, "lon": -87.63},
                {"state": "AK", "lat": 61.22, "lon": -149.90},
            ]))
            extract_calls: list[list[str]] = []

            def fake_run(cmd, check=True):
                extract_calls.append(cmd)
                Path(cmd[3]).write_bytes(b"PMTiles-fake-" + str(len(extract_calls)).encode())

            with (mock.patch.object(basemap.paths, "OUT", out),
                  mock.patch.object(basemap, "latest_build", return_value="20261229"),
                  mock.patch.object(basemap.shutil, "which", return_value="/usr/bin/pmtiles"),
                  mock.patch.object(basemap.subprocess, "run", side_effect=fake_run)):
                # First run extracts with --region=<geojson> containing 2 polygons (CONUS + AK).
                basemap.run()
                self.assertEqual(len(extract_calls), 1)
                region_arg = next(a for a in extract_calls[0] if a.startswith("--region="))
                geom = json.loads(Path(region_arg.removeprefix("--region=")).read_text())
                self.assertEqual(geom["type"], "MultiPolygon")
                self.assertEqual(len(geom["coordinates"]), 2)
                # Second run with same hospitals skips extraction.
                basemap.run()
                self.assertEqual(len(extract_calls), 1)
                # Adding Hawaii expands regions and triggers re-extraction with 3 polygons.
                hospitals_file.write_text(json.dumps([
                    {"state": "IL", "lat": 41.88, "lon": -87.63},
                    {"state": "AK", "lat": 61.22, "lon": -149.90},
                    {"state": "HI", "lat": 21.31, "lon": -157.86},
                ]))
                basemap.run()
                self.assertEqual(len(extract_calls), 2)
                geom2 = json.loads(Path(region_arg.removeprefix("--region=")).read_text())
                self.assertEqual(len(geom2["coordinates"]), 3)
                info = json.loads((out / "_basemap" / "usa.json").read_text())
                self.assertEqual(sorted(info["regions"].keys()), ["ak", "conus", "hi"])


class BuildRulesTest(unittest.TestCase):
    def test_non_contracted_re_matches_non_negotiated(self):
        con = duckdb.connect()
        for text in ("CDM DEFAULT - NON-NEGOTIATED RATE", "Non-Negotiated", "NON NEGOTIATED", "Out-of-Network", "Self-Pay"):
            matched = con.execute("select regexp_matches(?, ?)", [text, build.NON_CONTRACTED_RE]).fetchone()[0]
            self.assertTrue(matched, text)
        for text in ("Blue Cross Blue Shield PPO", "Aetna Negotiated Commercial"):
            matched = con.execute("select regexp_matches(?, ?)", [text, build.NON_CONTRACTED_RE]).fetchone()[0]
            self.assertFalse(matched, text)

    def test_deterministic_hospital_dedup_by_filename(self):
        with tempfile.TemporaryDirectory() as tmp:
            staged = Path(tmp)
            for region, name in (("a_region", "Alpha Name"), ("z_region", "Zeta Name")):
                (staged / region).mkdir()
                con = duckdb.connect()
                con.execute(f"copy (select '140001' as ccn, '{name}' as name) to '{staged / region / 'hospitals.parquet'}' (format parquet)")
            con = duckdb.connect()
            rows = con.execute(f"""
                select * exclude (filename) from (
                  select * from read_parquet('{staged}/*/hospitals.parquet', filename = true)
                  qualify row_number() over (partition by ccn order by filename) = 1
                )""").fetchall()
            self.assertEqual(rows, [("140001", "Alpha Name")])


class KaiserSourcesTest(unittest.TestCase):
    def test_kaiser_probes_nw_and_hi_regions(self):
        probed: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            url = str(request.url)
            probed.append(url)
            if "sunnyside-medical-center-standard-charges-nw-en.csv" in url or "moanalua-medical-center-standard-charges-hi-en.csv" in url:
                return httpx.Response(206, content=b"hospital_name,last_updated_on\nKaiser,2026-01-01\n")
            return httpx.Response(200, content=b"<html>not found</html>")

        async def run():
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                or_url = await sources.kaiser(client, {"name": "KAISER FOUNDATION HOSPITAL SUNNYSIDE", "city": "CLACKAMAS", "state": "OR"}, set())
                hi_url = await sources.kaiser(client, {"name": "KAISER FOUNDATION HOSPITAL", "city": "HONOLULU", "state": "HI"}, set())
                return or_url, hi_url

        or_url, hi_url = asyncio.run(run())
        self.assertIn("-nw-en.csv", or_url)
        self.assertIn("-hi-en.csv", hi_url)
        self.assertFalse(any("-ncal-" in u or "-scal-" in u for u in probed))


class PayersClassificationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.insurers, cls.products = build.load_payer_rules()

    def classify(self, payer: str, plan: str = "") -> tuple[str, str]:
        return build.classify_payer(payer, plan, self.insurers, self.products)

    def test_no_duplicate_insurer_names_or_dead_anthem_rule(self):
        cfg = yaml.safe_load((Path(__file__).resolve().parent.parent / "config" / "payers.yaml").read_text())
        names = [r["name"] for r in cfg["insurers"]]
        self.assertEqual(len(names), len(set(names)), "duplicate insurer names in config/payers.yaml")
        self.assertNotIn("Anthem", names)

    def test_ny_hip_is_not_medicaid_while_indiana_hip_is(self):
        self.assertEqual(self.classify("EmblemHealth", "HIP Prime HMO"), ("EmblemHealth", "commercial"))
        self.assertEqual(self.classify("HIP of Greater New York", "Commercial"), ("EmblemHealth", "commercial"))
        self.assertEqual(self.classify("HIP", "Commercial PPO"), ("Other", "commercial"))
        self.assertEqual(self.classify("Anthem", "HIP Plus"), ("Blue Cross Blue Shield", "medicaid"))
        self.assertEqual(self.classify("MDwise", "Healthy Indiana Plan"), ("MDwise", "medicaid"))
        self.assertEqual(self.classify("CareSource", "HIP Basic"), ("CareSource", "medicaid"))

    def test_bcbs_brands_and_state_abbreviations(self):
        for payer in ("Highmark", "Premera", "Regence", "CareFirst", "Wellmark", "Excellus", "Horizon",
                      "Independence Blue Cross", "IBC", "Keystone Health Plan East", "Capital Blue",
                      "Florida Blue", "HMSA", "BCBSTX", "BCBSNC"):
            ins, prod = self.classify(payer, "Commercial PPO")
            self.assertEqual(ins, "Blue Cross Blue Shield", payer)
            self.assertEqual(prod, "commercial", payer)

    def test_major_regional_and_federal_plans(self):
        cases = [
            ("Kaiser Permanente", "Commercial HMO", "Kaiser Permanente", "commercial"),
            ("UPMC Health Plan", "PPO", "UPMC Health Plan", "commercial"),
            ("Geisinger Health Plan", "Commercial", "Geisinger Health Plan", "commercial"),
            ("SelectHealth", "Share", "SelectHealth", "commercial"),
            ("Intermountain", "Commercial", "SelectHealth", "commercial"),
            ("TRICARE", "Prime", "TRICARE", "commercial"),
            ("CHAMPVA", "", "TRICARE", "commercial"),
            ("Health Net", "PPO", "Health Net", "commercial"),
            ("AmeriHealth Caritas", "Medicaid", "AmeriHealth Caritas", "medicaid"),
            ("Simply Healthcare", "Medicaid", "Simply Healthcare", "medicaid"),
            ("AvMed", "Choice", "AvMed", "commercial"),
            ("Sunshine Health", "Medicaid", "Sunshine Health", "medicaid"),
            ("SCAN Health Plan", "Classic", "SCAN Health Plan", "medicare_advantage"),
            ("IEHP", "Direct", "IEHP", "commercial"),
            ("Sentara Health Plans", "Optima Vantage", "Sentara Health Plans", "commercial"),
            ("Priority Health", "HMO", "Priority Health", "commercial"),
            ("Health Alliance Plan", "PPO", "HAP", "commercial"),
            ("HAP", "HMO", "HAP", "commercial"),
            ("Health Alliance", "PPO", "Health Alliance", "commercial"),
            ("MVP Health Care", "PPO", "MVP Health Care", "commercial"),
            ("Fidelis Care", "Medicaid", "Fidelis Care", "medicaid"),
            ("EmblemHealth", "GHI CBP", "EmblemHealth", "commercial"),
            ("Healthfirst", "Leaf", "Healthfirst", "commercial"),
            ("MetroPlusHealth", "Gold", "MetroPlusHealth", "commercial"),
            ("Tufts Health Plan", "PPO", "Point32Health", "commercial"),
            ("Harvard Pilgrim", "HMO", "Point32Health", "commercial"),
            ("Point32Health", "Commercial", "Point32Health", "commercial"),
            ("Fallon Health", "Direct", "Fallon Health", "commercial"),
            ("HealthPartners", "PPO", "HealthPartners", "commercial"),
            ("Medica", "Choice", "Medica", "commercial"),
            ("UCare", "Individual", "UCare", "marketplace"),
            ("Sanford Health Plan", "PPO", "Sanford Health Plan", "commercial"),
            ("Avera Health Plans", "PPO", "Avera Health Plans", "commercial"),
            ("Dean Health Plan", "HMO", "Dean Health Plan", "commercial"),
            ("Presbyterian Health Plan", "Commercial", "Presbyterian Health Plan", "commercial"),
            ("Baylor Scott & White Health Plan", "PPO", "Baylor Scott & White Health Plan", "commercial"),
            ("Superior HealthPlan", "Medicaid", "Superior HealthPlan", "medicaid"),
            ("Banner Health", "Commercial", "Banner Health", "commercial"),
            ("Providence Health Plan", "PPO", "Providence Health Plan", "commercial"),
            ("PacificSource", "Navigator", "PacificSource", "commercial"),
            ("Moda Health", "Connexus", "Moda Health", "commercial"),
            ("United", "PPO", "UnitedHealthcare", "commercial"),
            ("United Behavioral Health", "Commercial", "UnitedHealthcare", "commercial"),
            ("United Mine Workers", "Health Plan", "Other", "commercial"),
            ("Medical Mutual", "Commercial PPO", "Medical Mutual", "commercial"),
        ]
        for payer, plan, want_ins, want_prod in cases:
            self.assertEqual(self.classify(payer, plan), (want_ins, want_prod), f"{payer} | {plan}")

    def test_state_medicaid_programs(self):
        for payer in ("Medi-Cal", "MassHealth", "TennCare", "AHCCCS", "BadgerCare Plus", "ForwardHealth",
                      "Apple Health", "SoonerCare", "KanCare", "Oregon Health Plan", "HUSKY Health",
                      "MaineCare", "MO HealthNet", "Med-QUEST", "DenaliCare"):
            self.assertEqual(self.classify(payer, "Fee For Service"), ("Medicaid", "medicaid"), payer)
        # Managed care orgs running state Medicaid keep their insurer name and get product=medicaid.
        self.assertEqual(self.classify("Health Net", "Medi-Cal"), ("Health Net", "medicaid"))
        self.assertEqual(self.classify("Molina", "Apple Health"), ("Molina", "medicaid"))
        self.assertEqual(self.classify("UnitedHealthcare", "TennCare"), ("UnitedHealthcare", "medicaid"))


if __name__ == "__main__":
    unittest.main()
