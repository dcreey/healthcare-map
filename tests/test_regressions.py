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


if __name__ == "__main__":
    unittest.main()
