"""Sync pipeline data with the GCS buckets defined in infra/terraform.

  push   local data/ -> buckets (staged Parquet per region, static site output, raw downloads
         if kept) and web/ -> the site bucket root (the website itself)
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


MIRROR = ["--delete-unmatched-destination-objects"]  # deletions (stale outputs) propagate too


@dataclass
class Tree:
    local: Path
    remote: str
    push_flags: list[str]
    pull: bool = True  # raw downloads are disposable: re-fetch rather than pull
    pull_flags: tuple[str, ...] = ()


def trees() -> list[Tree]:
    b = yaml.safe_load((paths.CONFIG / "gcp.yaml").read_text())["buckets"]
    return [
        Tree(paths.STAGED, f"gs://{b['staged']}", MIRROR),
        Tree(paths.RAW, f"gs://{b['raw']}", [], pull=False),
        # The unified nationwide output lives under its own prefix, not the bucket root: mirroring
        # it straight to the root would delete the web app files below as "unmatched."
        Tree(paths.OUT / "data", f"gs://{b['site']}/data",
             [*MIRROR, "--cache-control", "public, max-age=3600"]),
        Tree(paths.OUT / "_basemap", f"gs://{b['site']}/basemap", MIRROR, pull=False),
        # The web app lives at the site bucket's root, next to `data/` and `basemap/`. Not
        # mirrored: deleting unmatched objects at the root would delete those.
        Tree(paths.ROOT / "web", f"gs://{b['site']}", ["--cache-control", "no-cache"], pull=False),
    ]


def _rsync(src: str, dst: str, flags: list[str] | tuple[str, ...]) -> None:
    gcloud = shutil.which("gcloud")
    if not gcloud:
        raise SystemExit("gcloud not found; run inside `mise exec --` (see docs/infrastructure.md)")
    cmd = [gcloud, "storage", "rsync", "--recursive", "--gzip-in-flight-all", *flags, src, dst]
    print("  gcloud " + " ".join(cmd[1:]), flush=True)
    subprocess.run(cmd, check=True)


def push() -> None:
    for t in trees():
        if t.local.exists() and any(t.local.iterdir()):
            _rsync(str(t.local), t.remote, t.push_flags)


def pull() -> None:
    for t in trees():
        if t.pull:
            paths.ensure(t.local)
            _rsync(t.remote, str(t.local), t.pull_flags)
