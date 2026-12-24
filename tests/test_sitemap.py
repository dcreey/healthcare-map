"""Run: uv run python -m unittest discover -s tests -p "test_*.py"
The sitemap lists every public page with a lastmod, robots.txt points to it, llms.txt names the same pages, and
`push` uploads all three (web/ is uploaded whole by storage.push)."""

import re
import tempfile
import shutil
import unittest
from unittest import mock
import xml.etree.ElementTree as ET
from pathlib import Path

from pipeline import sitemap, storage

WEB = Path(__file__).resolve().parent.parent / "web"
NS = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}


class SitemapTest(unittest.TestCase):
    def test_every_page_has_a_lastmod_date(self):
        root = ET.fromstring(sitemap.render("2026-12-23"))
        urls = root.findall("s:url", NS)
        self.assertEqual([u.findtext("s:loc", namespaces=NS) for u in urls], [sitemap.SITE + p for p in sitemap.PAGES])
        for u in urls:
            self.assertRegex(u.findtext("s:lastmod", namespaces=NS), r"^\d{4}-\d\d-\d\d$")
        self.assertLessEqual(len(urls), 50_000)  # past that: a sitemap index

    def test_committed_files_agree(self):
        locs = [u.findtext("s:loc", namespaces=NS) for u in ET.parse(WEB / "sitemap.xml").getroot().findall("s:url", NS)]
        self.assertEqual(locs, [sitemap.SITE + p for p in sitemap.PAGES])
        self.assertIn(f"Sitemap: {sitemap.SITE}/sitemap.xml", (WEB / "robots.txt").read_text())
        llms = (WEB / "llms.txt").read_text()
        for loc in locs:
            self.assertIn(loc, llms)
        self.assertRegex(llms, r"https://usefulailab\.org/llms\.txt")

    def test_data_date_is_the_build_date(self):
        with tempfile.TemporaryDirectory() as d:
            meta = Path(d) / "meta.json"
            meta.write_text('{"built": "2026-12-23", "data_dates": {"newest": "2026-10-14"}}')
            self.assertEqual(sitemap.data_date(meta), "2026-12-23")

    def test_push_uploads_a_fresh_sitemap_with_the_site_files(self):
        with mock.patch.object(sitemap, "data_date", return_value="2026-12-23"):  # CI has no data/out
            out = storage.stamped_web()
        try:
            names = {p.name for p in out.iterdir()}
            self.assertTrue({"sitemap.xml", "robots.txt", "llms.txt", "index.html"} <= names)
            self.assertRegex((out / "sitemap.xml").read_text(), r"<lastmod>\d{4}-\d\d-\d\d</lastmod>")
        finally:
            shutil.rmtree(out)


if __name__ == "__main__":
    unittest.main()
