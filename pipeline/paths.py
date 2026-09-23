"""Where pipeline data lives.

DATA_ROOT defaults to ./data. Layout:
  raw/     downloads as fetched; safe to delete, re-fetched on demand
  staged/  normalized Parquet, the pipeline's working tables (per metro, plus _national/)
  out/     static site output (JSON shards, open dataset)
"""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config"
DATA = Path(os.environ.get("DATA_ROOT", ROOT / "data"))
RAW = DATA / "raw"
STAGED = DATA / "staged"
OUT = DATA / "out"
NATIONAL = STAGED / "_national"  # data shared by all metros (e.g. Medicare benchmark)


def ensure(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path
