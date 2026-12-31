"""Generate web/sitemap.xml stamped with meta.json's build date."""

import datetime
import json
from pathlib import Path

from . import paths

SITE = "https://medical-costs.usefulailab.org"
PAGES = ["/"]


def data_date(meta_file: Path | None = None) -> str:
    meta = json.loads((meta_file or paths.OUT / "data" / "meta.json").read_text())
    return datetime.date.fromisoformat(meta["built"]).isoformat()


def render(lastmod: str) -> str:
    urls = "".join(f"  <url><loc>{SITE}{p}</loc><lastmod>{lastmod}</lastmod></url>\n" for p in PAGES)
    return f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{urls}</urlset>\n'


def write(dest: Path, lastmod: str | None = None) -> None:
    dest.write_text(render(lastmod or data_date()))


if __name__ == "__main__":  # python -m pipeline.sitemap: refresh the committed web/sitemap.xml
    write(paths.ROOT / "web" / "sitemap.xml")
