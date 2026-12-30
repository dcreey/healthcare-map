"""Run: uv run python -m unittest discover -s tests -p "test_*.py"
Regressions: a scheme-less source-page-url in a cms-hpt.txt crashed `discover`; a build with nothing changed crashed
`stage_rates` (duckdb's executemany rejects an empty list)."""

import asyncio
import tempfile
import unittest
from pathlib import Path

import duckdb
import httpx

from pipeline import build, discover


class SchemeLessUrlTest(unittest.TestCase):
    def test_host_without_scheme_is_resolved(self):
        hpt = "https://www.rush.edu/cms-hpt.txt"
        self.assertEqual(discover.normalize_url("/www.rush.edu/patients-visitors/billing/cost-care", hpt),
                         "https://www.rush.edu/patients-visitors/billing/cost-care")

    def test_find_files_skips_a_url_it_cannot_fetch(self):
        def handler(request):
            raise AssertionError(f"fetched {request.url}")

        async def run():
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                return await discover.find_files(client, "/www.rush.edu/patients-visitors/billing/cost-care")
        self.assertEqual(asyncio.run(run()), [])


class StageRatesEmptyTest(unittest.TestCase):
    def test_nothing_to_rebuild(self):
        with tempfile.TemporaryDirectory() as tmp:
            region = Path(tmp) / "illinois"
            (region / "charges").mkdir(parents=True)
            con = duckdb.connect()
            self.assertEqual(build.stage_rates(con, [region], only=set()), (0, 0))
            self.assertEqual(con.execute("select count(*) from payers").fetchone()[0], 0)


def _hosp(ccn: str, name: str, address: str, city: str, state: str, zip5: str) -> dict:
    num, street, _ = discover.parse_address(address)
    return {
        "ccn": ccn, "state": state, "zip5": zip5, "number": num, "street": street,
        "city": city, "norm_name": discover.normalize_name(name),
    }


class AddressAndMatchingTest(unittest.TestCase):
    def test_parse_address_edge_cases(self):
        self.assertEqual(
            discover.parse_address("3181 S.W. SAM JACKSON PARK RD., PORTLAND, OR 972393098"),
            ("3181", "sw sam jackson park rd", "97239"),
        )
        self.assertEqual(
            discover.parse_address('"1000 W CARSON ST, TORRANCE, CALIFORNIA, 90502"'),
            ("1000", "w carson st", "90502"),
        )
        self.assertEqual(
            discover.parse_address("Essentia Health Fargo, 3000 32nd Ave S Fargo, ND 58103"),
            ("3000", "32nd ave s fargo", "58103"),
        )
        self.assertEqual(
            discover.parse_address("P O BOX 1990, 10 EAST 31ST, KEARNEY NE 68848"),
            ("10", "e 31st", "68848"),
        )
        self.assertEqual(
            discover.parse_address("320W 18th St, Hopkinsville KY 42240"),
            ("320", "w 18th st", "42240"),
        )
        self.assertEqual(
            discover.parse_address("W 800 FIFTH AVENUE, SPOKANE WA 99210"),
            ("800", "w 5th ave", "99210"),
        )
        self.assertEqual(
            discover.parse_address("621 TENTH STREET, NIAGARA FALLS NY 14302"),
            ("621", "10th st", "14302"),
        )

    def test_match_mrf_renamed_truncated_zip(self):
        hs = [_hosp("330141", "LONG ISLAND COMMUNITY HOSPITAL", "101 HOSPITAL ROAD", "PATCHOGUE", "NY", "11772")]
        probe = {
            "hospital_name": "NYU Langone Hospital - Suffolk",
            "location_name": "NYU Langone Hospital - Suffolk",
            "addresses": ["101 Hospital Road, Patchogue, NY 1177"],
        }
        self.assertEqual([c for c, _, _ in discover.match_mrf(probe, hs)], ["330141"])

    def test_match_mrf_hq_address_satellite_without_breaking_parent_header(self):
        ca = [
            _hosp("050348", "UCI HEALTH-ORANGE", "101 CITY DRIVE SOUTH", "ORANGE", "CA", "92868"),
            _hosp("050570", "UCI HEALTH - FOUNTAIN VALLEY", "17100 EUCLID STREET", "FOUNTAIN VALLEY", "CA", "92708"),
        ]
        probe_fv = {
            "hospital_name": "UCI Health - Fountain Valley",
            "location_name": "UCI Health - Fountain Valley",
            "addresses": ["101 City Drive South, Orange, CA 92868"],
        }
        self.assertEqual([c for c, _, _ in discover.match_mrf(probe_fv, ca)], ["050570"])

        tx = [
            _hosp("450051", "METHODIST DALLAS MEDICAL CENTER", "1441 N BECKLEY AVE", "DALLAS", "TX", "75203"),
            _hosp("450537", "METHODIST RICHARDSON MEDICAL CENTER", "2831 E PRESIDENT GEORGE BUSH HWY", "RICHARDSON", "TX", "75082"),
        ]
        probe_rich = {
            "hospital_name": "Methodist Hospitals of Dallas",
            "location_name": "Methodist Richardson Medical Center",
            "addresses": ["2831 E President George Bush Hwy, Richardson, TX 75082"],
        }
        self.assertEqual([c for c, _, _ in discover.match_mrf(probe_rich, tx)], ["450537"])

    def test_match_mrf_rejects_rehab_and_colocated_wrong_zip(self):
        nh = [_hosp("300001", "CONCORD HOSPITAL", "250 PLEASANT ST", "CONCORD", "NH", "03301")]
        rehab = {
            "hospital_name": "Encompass Health Rehabilitation Hospital of Concord",
            "location_name": "Encompass Health Rehabilitation Hospital of Concord",
            "addresses": ["254 Pleasant St, Concord, NH 03301"],
        }
        self.assertEqual(discover.match_mrf(rehab, nh), [])

        ne = [
            _hosp("280081", "CHI HEALTH IMMANUEL", "6901 N 72ND ST", "OMAHA", "NE", "68112"),
            _hosp("280133", "NEBRASKA SPINE HOSPITAL, LLC", "6901 NORTH 72ND ST, STE 20300", "OMAHA", "NE", "68122"),
        ]
        immanuel = {
            "hospital_name": "ALEGENT HEALTH IMMANUEL MEDICAL CENTER",
            "location_name": "CHI Health Immanuel",
            "addresses": ["6901 N 72nd St, Omaha, NE 68112"],
        }
        self.assertEqual([c for c, _, _ in discover.match_mrf(immanuel, ne)], ["280081"])

    def test_unwrap_proofpoint_and_vendor_shortcuts(self):
        wrapped = "https://urldefense.com/v3/__https:/search.hospitalpriceindex.com/hpi2/machineReadable/Test/100109__;!!abc$"
        self.assertEqual(
            discover.unwrap_link(wrapped),
            "https://search.hospitalpriceindex.com/hpi2/machineReadable/Test/100109",
        )

        html = (
            '<a href="https://www.cdmpricing.com/6e8a5a2ffad6b97f31198aa99dbc26b1/standard-charges">Prices</a>'
            '<a href="https://hospitalpricedisclosure.com/default.aspx?pi=GHTQ44J*_*E3x3DAwvDCwqZA*-*">MRF</a>'
        )
        def handler(request):
            return httpx.Response(200, text=html)

        async def run():
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                return await discover.find_files(client, "https://example.org/pricing", depth=0)

        urls = asyncio.run(run())
        self.assertIn("https://apim.services.craneware.com/api-pricing-transparency/api/public/6e8a5a2ffad6b97f31198aa99dbc26b1/charges/mrf", urls)
        self.assertIn("https://hospitalpricedisclosure.com/download.aspx?pi=GHTQ44J*_*E3x3DAwvDCwqZA*-*", urls)

    def test_web_app_data_skips_aem_model_json(self):
        self.assertIsNotNone(discover._WEB_APP_DATA.search("https://www.unchealth.org/records-insurance/standard-charges.model.json"))
        self.assertIsNone(discover._WEB_APP_DATA.search("https://www.unchealth.org/files/standard-charges.json"))


class DataQualityRulesTest(unittest.TestCase):
    def _eval_rate(self, **row):
        import duckdb
        from pipeline import build
        defaults = dict(
            code_type="CPT", code="27447", gross=None, cash=None, max=None,
            negotiated_dollar=None, negotiated_percentage=None, methodology="fee schedule",
            median_amount=None, modifiers=None,
        )
        defaults.update(row)
        con = duckdb.connect()
        cols = list(defaults.keys())
        vals = list(defaults.values())
        con.execute(
            "create table t (code_type varchar, code varchar, gross double, cash double, max double, "
            "negotiated_dollar double, negotiated_percentage double, methodology varchar, median_amount double, modifiers varchar)"
        )
        con.execute("insert into t values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", vals)
        return con.execute(
            f"select {build.RATE_SQL}, {build.IMPLAUSIBLE_DOLLAR}, {build.IMPLAUSIBLE_MEDIAN}, {build.UNMODIFIED_SQL} from t"
        ).fetchone()

    def test_implausible_dollar_catches_null_gross_multipliers_pct_and_drg_junk(self):
        # DQ-25: Trinity null-gross multiplier ($9.72 vs $39,409 cash)
        rate, impl, _, _ = self._eval_rate(code_type="CPT", code="27447", cash=39409.48, negotiated_dollar=9.72)
        self.assertIsNone(rate); self.assertTrue(impl)
        # DQ-25: DMC null-gross/null-cash multiplier ($1.00 vs $11,318 max)
        rate, impl, _, _ = self._eval_rate(code_type="CPT", code="27447", max=11318.0, negotiated_dollar=1.0)
        self.assertIsNone(rate); self.assertTrue(impl)
        # Safe: real $5.73 venipuncture with null gross/cash and high max must NOT be dropped
        rate, impl, _, _ = self._eval_rate(code_type="CPT", code="36415", max=2468.0, negotiated_dollar=5.73)
        self.assertAlmostEqual(rate, 5.73); self.assertFalse(impl)
        # DQ-25: Percentage entered in negotiated_dollar (Jasper Memorial)
        rate, impl, _, _ = self._eval_rate(
            code_type="CPT", code="70486", gross=1346.5, negotiated_dollar=53.56,
            methodology="percent of total billed charges",
        )
        self.assertIsNone(rate); self.assertTrue(impl)
        # DQ-25: Inpatient MS-DRG <= $100 falls back to valid median_amount (Elmore)
        rate, impl, _, _ = self._eval_rate(
            code_type="MS-DRG", code="871", gross=17790.0, negotiated_dollar=100.0, median_amount=16060.8,
        )
        self.assertAlmostEqual(rate, 16060.8); self.assertTrue(impl)
        # DQ-07: Heywood $2,468 on $22 venipuncture caught (>= $2,000 and > 100x gross)
        rate, impl, _, _ = self._eval_rate(code_type="CPT", code="36415", gross=22.0, negotiated_dollar=2468.0)
        self.assertIsNone(rate); self.assertTrue(impl)
        # Safe: $0.01 / $1.00 placeholder gross with legitimate $4,351 drug / $2,085 CPT kept
        rate, impl, _, _ = self._eval_rate(code_type="HCPCS", code="J9271", gross=0.01, negotiated_dollar=4351.81)
        self.assertAlmostEqual(rate, 4351.81); self.assertFalse(impl)
        rate, impl, _, _ = self._eval_rate(code_type="CPT", code="15240", gross=1.0, negotiated_dollar=2085.03)
        self.assertAlmostEqual(rate, 2085.03); self.assertFalse(impl)

    def test_implausible_median_catches_placeholders_and_absurd_cpts_preserves_hcpcs(self):
        # DQ-05: Baystate $0.01 placeholder median rejected
        rate, _, impl_m, _ = self._eval_rate(code_type="CPT", code="80053", gross=77.0, median_amount=0.01)
        self.assertIsNone(rate); self.assertTrue(impl_m)
        # DQ-05: Trinity Grand Haven $51,936.78 median on $108 office visit rejected
        rate, _, impl_m, _ = self._eval_rate(code_type="CPT", code="99213", gross=108.0, median_amount=51936.78)
        self.assertIsNone(rate); self.assertTrue(impl_m)
        # Safe: HCPCS per-mg drug ($0.03) and multi-unit infusion ($42,245 vs $167/unit) preserved
        rate, _, impl_m, _ = self._eval_rate(code_type="HCPCS", code="J1938", median_amount=0.03)
        self.assertAlmostEqual(rate, 0.03); self.assertFalse(impl_m)
        rate, _, impl_m, _ = self._eval_rate(code_type="HCPCS", code="J2350", gross=167.53, median_amount=42245.12)
        self.assertAlmostEqual(rate, 42245.12); self.assertFalse(impl_m)

    def test_unmodified_sql_accepts_null_na_strings(self):
        for m in (None, "", "  ", "NULL", "na", "N/A"):
            self.assertTrue(self._eval_rate(modifiers=m)[3], m)
        for m in ("26", "TC", "50"):
            self.assertFalse(self._eval_rate(modifiers=m)[3], m)

    def test_ms_drg_normalization_does_not_truncate_5_digit_codes(self):
        import duckdb
        from pipeline import build
        con = duckdb.connect()
        expr = (
            "case when regexp_full_match(raw_code, '^\\D*[0-9]{1,3}\\D*$') "
            "then lpad(regexp_extract(raw_code, '([0-9]{1,3})', 1), 3, '0') else raw_code end"
        )
        got = dict(con.execute(
            f"select raw_code, {expr} from (values ('470'), ('4'), ('MS-DRG 871'), ('87118'), ('A4649')) t(raw_code)"
        ).fetchall())
        self.assertEqual(got["470"], "470")
        self.assertEqual(got["4"], "004")
        self.assertEqual(got["MS-DRG 871"], "871")
        self.assertEqual(got["87118"], "87118")
        self.assertEqual(got["A4649"], "A4649")
        # Confirm build.WELL_FORMED_CODE rejects 87118 / A4649 as MS-DRG
        wf = con.execute(
            f"select code, {build.WELL_FORMED_CODE} from (values ('MS-DRG','470'), ('MS-DRG','87118'), ('MS-DRG','A4649')) t(code_type, code)"
        ).fetchall()
        self.assertEqual(wf, [("470", True), ("87118", False), ("A4649", False)])

    def test_cms_validate_detect_schema_version(self):
        import tempfile
        from pathlib import Path
        from pipeline import cms_validate

        with tempfile.TemporaryDirectory() as d:
            p_json = Path(d) / "a.json"
            p_json.write_text('{"hospital_name":"Test","version":"2.2.0"}')
            self.assertEqual(cms_validate.detect_schema_version(p_json, "json"), ("2.2.0", "v2.2"))

            p_json3 = Path(d) / "b.json"
            p_json3.write_text('{"hospital_name":"Test","version":"3.0.0"}')
            self.assertEqual(cms_validate.detect_schema_version(p_json3, "json"), ("3.0.0", "v3.0"))

            p_csv = Path(d) / "c.csv"
            p_csv.write_text("hospital_name,last_updated_on,version\nTest,2026-01-01,2.0.0\n")
            self.assertEqual(cms_validate.detect_schema_version(p_csv, "csv"), ("2.0.0", "v2.1"))


if __name__ == "__main__":
    unittest.main()
