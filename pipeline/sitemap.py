"""web/sitemap.xml: every public page of the site, each with the date its data was built.

The site is one page. Every view (a search, a hospital card, a map position) lives in the URL after the `#`,
which search engines drop, so there is nothing more to list: one URL. If the site ever gets real per-hospital or
per-procedure pages, list them here (more than 50,000 URLs: a sitemap index pointing to files of up to 50,000).
`push` writes it into the copy of web/ it uploads (storage.stamped_web), so lastmod always follows the data.
"""

import datetime
import json
from pathlib import Path

from . import paths

SITE = "https://medical-costs.usefulailab.org"
PAGES = ["/"]


def data_date(meta_file: Path | None = None) -> str:
    """The day the data was last built (meta.json, written by build): when the page's numbers last changed."""
    meta = json.loads((meta_file or paths.OUT / "data" / "meta.json").read_text())
    return datetime.date.fromisoformat(meta["built"]).isoformat()


def render(lastmod: str) -> str:
    urls = "".join(f"  <url><loc>{SITE}{p}</loc><lastmod>{lastmod}</lastmod></url>\n" for p in PAGES)
    return f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{urls}</urlset>\n'


def write(dest: Path, lastmod: str | None = None) -> None:
    dest.write_text(render(lastmod or data_date()))


if __name__ == "__main__":  # python -m pipeline.sitemap: refresh the committed web/sitemap.xml
    write(paths.ROOT / "web" / "sitemap.xml")
