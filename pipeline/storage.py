"""Sync pipeline data with the GCS buckets defined in infra/terraform.

  push   local data/ -> buckets (staged Parquet, static site output, raw downloads if kept)
  pull   buckets -> local data/ (fresh machine: restore staged data so steps run incrementally)

Uses `gcloud storage rsync`: incremental (only changed files move) and parallel.
Bucket names come from config/gcp.yaml, which mirrors the Terraform outputs.
"""

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import yaml

from . import paths
from .metro import Metro

MIRROR = ["--delete-unmatched-destination-objects"]  # deletions (stale outputs) propagate too
TOP_LEVEL_ONLY = ["--exclude", r"^[^/]+/"]


@dataclass
class Tree:
    local: Path
    remote: str
    push_flags: list[str]
    pull: bool = True  # raw downloads are disposable: re-fetch rather than pull
    pull_flags: tuple[str, ...] = ()


def trees(metro: Metro) -> list[Tree]:
    b = yaml.safe_load((paths.CONFIG / "gcp.yaml").read_text())["buckets"]
    return [
        Tree(paths.STAGED / metro.id, f"gs://{b['staged']}/{metro.id}", MIRROR),
        Tree(paths.STAGED, f"gs://{b['staged']}/_national", TOP_LEVEL_ONLY),  # e.g. Medicare benchmark
        Tree(paths.OUT / metro.id, f"gs://{b['site']}/{metro.id}",
             [*MIRROR, "--cache-control", "public, max-age=3600"]),
        Tree(paths.RAW / metro.id, f"gs://{b['raw']}/{metro.id}", [], pull=False),
    ]


def _rsync(src: str, dst: str, flags: list[str] | tuple[str, ...]) -> None:
    gcloud = shutil.which("gcloud")
    if not gcloud:
        raise SystemExit("gcloud not found; run inside `mise exec --` (see docs/infrastructure.md)")
    cmd = [gcloud, "storage", "rsync", "--recursive", "--gzip-in-flight-all", *flags, src, dst]
    print("  gcloud " + " ".join(cmd[1:]), flush=True)
    subprocess.run(cmd, check=True)


def push(metro: Metro) -> None:
    for t in trees(metro):
        if t.local.exists() and any(t.local.iterdir()):
            _rsync(str(t.local), t.remote, t.push_flags)


def pull(metro: Metro) -> None:
    for t in trees(metro):
        if t.pull:
            paths.ensure(t.local)
            _rsync(t.remote, str(t.local), t.pull_flags)
