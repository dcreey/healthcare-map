"""Sync pipeline data with the GCS buckets defined in infra/terraform.

  push   local data/ -> buckets (staged Parquet per region, static site output, raw downloads
         if kept) and web/ -> the site bucket root (the website itself)
  prune  one-off: delete the old loose price shards (data/code, data/service) from the site bucket,
         once the site is serving packs
  pull   buckets -> local data/ (fresh machine: restore staged data so steps run incrementally)

Uses `gcloud storage rsync`: incremental (only changed files move) and parallel.
Bucket names come from config/gcp.yaml, which mirrors the Terraform outputs.
"""

import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import yaml

from . import files, paths, sitemap


MIRROR = ["--delete-unmatched-destination-objects"]  # deletions (stale outputs) propagate too
# Caching (docs/cdn.md, "Caching"). The Cloud Run service ignores this object metadata: web/_config/nginx.conf
# sets the headers visitors get. There, files with a content hash in their name, and any request with ?v=, are
# cached forever; map fonts and icons for a year at the CDN; everything else is re-checked every 60 seconds, so a
# push needs no CDN purge (stamped_web() puts the ?v= on app.js and styles.css).
FOREVER = ["--cache-control", "public, max-age=31536000, immutable"]
LONG = ["--cache-control", "public, max-age=300, s-maxage=31536000"]
# Largest file the site may publish: CDNs only cache files up to a size (512 MB on Cloudflare's free plan),
# and a cache miss on a big file is slow and costly. Bigger outputs must be split (see basemap.py).
MAX_FILE = 128 * 1024 * 1024
# Staged data that can be rebuilt from the rest: `rates` (derived from charges) and the build's per-ZIP3 and service
# caches. Syncing them would triple the staged bucket for no gain; the `code_hosp` caches (costly to rebuild) are kept.
STAGED_DERIVED = (r"(.*/)?([^/]+/rates/.*|_build/(svc|zip3)/.*)",)   # one regex: gcloud keeps only the last --exclude

RAW_SCRATCH = (rf"(.*/)?((duckdb_tmp|_tmp)/.*|[^/]*\{files.TMP_SUFFIX}$)",)   # one regex, as above


@dataclass
class Tree:
    local: Path
    remote: str
    push_flags: list[str]
    pull: bool = True  # raw downloads are disposable: re-fetch rather than pull
    pull_flags: tuple[str, ...] = ()
    files: str | None = None  # glob: copy just these files, no rsync (which would list the whole remote prefix)
    exclude: tuple[str, ...] = ()  # regexes (gcloud --exclude) for paths under `local` that are not synced


def trees() -> list[Tree]:
    """In publish order: a browser must never see a manifest or app that points at files not uploaded yet."""
    b = yaml.safe_load((paths.CONFIG / "gcp.yaml").read_text())["buckets"]
    site = f"gs://{b['site']}"
    return [
        Tree(paths.STAGED, f"gs://{b['staged']}", MIRROR, exclude=STAGED_DERIVED),
        # No --checksums-only: rsync's size + mtime check is enough because every write under data/raw keeps the
        # mtime of a file whose bytes didn't change (files.py). Checksums would hash all ~5 GB locally on every push
        # to save uploads that no longer happen. Not uploaded: temporary files a crash left behind (files.py) and
        # DuckDB's spill folders (ingest.py: work/duckdb_tmp, mrf/_tmp).
        Tree(paths.RAW, f"gs://{b['raw']}", [], pull=False, exclude=RAW_SCRATCH),
        # Price packs and metadata have content hashes in their names, so they never change once
        # published: cache them forever. The local copy keeps last build's files too (pack.py), so this
        # mirror leaves one previous generation in the bucket for pages still running on it.
        Tree(paths.OUT / "pack", f"{site}/pack", [*MIRROR, *FOREVER], pull=False),
        # The small shared files (hospitals, services index, ZIP centroids...). Copied, not mirrored.
        Tree(paths.OUT / "data", f"{site}/data/", LONG, pull=False, files="*.json"),
        # Base map: content-named pieces first, then the list naming them (basemap.py keeps the previous
        # build's pieces for pages still open on it). The whole archive, _basemap_full/, is never published.
        Tree(paths.OUT / "_basemap" / "tiles", f"{site}/basemap/tiles", [*MIRROR, *FOREVER], pull=False),
        Tree(paths.OUT / "_basemap" / "assets", f"{site}/basemap/assets", [*MIRROR, *LONG], pull=False),
        Tree(paths.OUT / "_basemap", f"{site}/basemap/", LONG, pull=False, files="usa.json"),
        # Says which pack files make up the current build: after the packs it names.
        Tree(paths.OUT / "manifest", f"{site}/manifest", [*MIRROR, *LONG], pull=False),
        # The web app lives at the site bucket root, last, so the page only changes once everything it
        # reads is there.
        Tree(paths.ROOT / "web", f"{site}/", LONG, pull=False, files="*"),
    ]


def _rsync(src: str, dst: str, flags: list[str] | tuple[str, ...], exclude: tuple[str, ...] = ()) -> None:
    gcloud = shutil.which("gcloud")
    if not gcloud:
        raise SystemExit("gcloud not found; run inside `mise exec --` (see docs/infrastructure.md)")
    cmd = [gcloud, "storage", "rsync", "--recursive", "--gzip-in-flight-all", *flags, *(f"--exclude={x}" for x in exclude), src, dst]
    print("  gcloud " + " ".join(cmd[1:]), flush=True)
    run_watched(cmd)


# A gcloud upload can hang for good, for example after the Mac's network address changes: 0% CPU, connections in
# CLOSE_WAIT, no bytes moving. If gcloud neither prints anything new nor uses CPU (it compresses, hashes and encrypts
# while bytes move) for STALL_SECONDS, its whole process group (gcloud starts worker processes) is killed and the command
# run again, up to TRIES times. rsync and cp are safe to repeat: rsync skips what already arrived.
STALL_SECONDS = 5 * 60
TRIES = 3
MIN_CPU_SECONDS = 0.5   # CPU the process group must use in a quiet stretch to count as working (idle threads use less)


def run_watched(cmd: list[str], stall: float = STALL_SECONDS, tries: int = TRIES) -> None:
    """subprocess.run(cmd, check=True), but a run that makes no progress for `stall` seconds is killed and retried."""
    for attempt in range(1, tries + 1):
        if _run_once(cmd, stall):
            return
        more = "trying again" if attempt < tries else "giving up"
        print(f"  gcloud made no progress for {stall / 60:g} minutes (attempt {attempt} of {tries}); killed it, {more}",
              flush=True)
    raise SystemExit(f"push stopped: gcloud stalled {tries} times (network down or changed?). Nothing after this step was "
                     f"uploaded; run the same command again when the network is back: {' '.join(cmd[1:4])} ...")


def _run_once(cmd: list[str], stall: float) -> bool:
    """Run cmd in its own process group, passing its output through. False if it stalled and was killed."""
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
    last = [time.monotonic()]   # when output last changed (written by the reader thread)

    def pump() -> None:
        prev = b""
        while chunk := proc.stdout.read1(1 << 16):
            sys.stdout.buffer.write(chunk)
            sys.stdout.flush()
            if chunk != prev:   # a progress line redrawn unchanged is not progress
                last[0] = time.monotonic()
            prev = chunk

    reader = threading.Thread(target=pump, daemon=True)
    reader.start()
    tick = min(1.0, stall / 4)
    seen, cpu = last[0], _group_cpu(proc.pid)
    try:
        while True:
            try:
                proc.wait(timeout=tick)
                break
            except subprocess.TimeoutExpired:
                pass
            if last[0] != seen:
                seen, cpu = last[0], _group_cpu(proc.pid)
            elif time.monotonic() - seen >= stall:
                now_cpu = _group_cpu(proc.pid)
                if now_cpu - cpu >= MIN_CPU_SECONDS:
                    seen, cpu = time.monotonic(), now_cpu
                else:
                    _kill_group(proc)
                    return False
    except BaseException:   # Ctrl-C doesn't reach a process in its own session: stop it here
        _kill_group(proc)
        raise
    finally:
        reader.join(5)
        proc.stdout.close()
    if proc.returncode:
        raise subprocess.CalledProcessError(proc.returncode, cmd)
    return True


def _group_cpu(pgid: int) -> float:
    """CPU seconds used so far by the processes in a group (`ps`, on macOS and Linux). 0 if it can't be read."""
    try:
        out = subprocess.run(["ps", "-A", "-o", "pgid=", "-o", "time="], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return 0.0
    total = 0.0
    for line in out.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[0] == str(pgid):
            days, _, clock = parts[1].rpartition("-")   # [[dd-]hh:]mm:ss[.cc]
            secs = 0.0
            for p in clock.split(":"):
                secs = secs * 60 + float(p)
            total += secs + int(days or 0) * 86400
    return total


def _kill_group(proc: subprocess.Popen) -> None:
    """SIGTERM the whole group, then SIGKILL whatever is left (workers too, even if gcloud itself has exited)."""
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(proc.pid, sig)
        except ProcessLookupError:
            break
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            pass
    proc.wait()


def _gcloud() -> str:
    gcloud = shutil.which("gcloud")
    if not gcloud:
        raise SystemExit("gcloud not found; run inside `mise exec --` (see docs/infrastructure.md)")
    return gcloud


def qa_gate() -> None:
    """Refuse to publish a build that `pipeline qa` has not passed (a NEW flag, or never run on this build)."""
    manifest, last = paths.OUT / "manifest" / "packs.json", paths.DATA / "qa" / "last.json"
    if not manifest.exists():
        return
    build = json.loads(manifest.read_text())["build"]
    result = json.loads(last.read_text()) if last.exists() else {}
    if result.get("build") != build:
        raise SystemExit(f"push refused: QA has not been run on build {build}; run `python -m pipeline qa`")
    if not result.get("ok"):
        raise SystemExit(f"push refused: QA found {result.get('new')} NEW flags on build {build}; see data/qa/report.md, "
                         "then fix the cause or record the flag in config/qa_known.yaml and run qa again")


def size_gate() -> None:
    """Refuse to publish a site file over MAX_FILE."""
    site = yaml.safe_load((paths.CONFIG / "gcp.yaml").read_text())["buckets"]["site"]
    big = []
    for t in trees():
        if not t.remote.startswith(f"gs://{site}") or not t.local.exists():
            continue
        files = t.local.glob(t.files) if t.files else t.local.rglob("*")
        big += [f"{p} ({p.stat().st_size / 2**20:,.0f} MiB)" for p in files if p.is_file() and p.stat().st_size > MAX_FILE]
    if big:
        raise SystemExit(f"push refused: site files over {MAX_FILE // 2**20} MiB (split them; see basemap.py):\n  " + "\n  ".join(big))


def push(web: bool = True) -> None:
    qa_gate()
    size_gate()
    for t in trees():
        if not (t.local.exists() and any(t.local.iterdir())):
            continue
        if not web and t.local == paths.ROOT / "web":
            continue
        if t.local == paths.RAW:
            # Lab rule 30: no cloud copy of data that can be fetched again from its source. The hospitals' files
            # are re-downloaded by ingest, so publishing no longer uploads them (5+ GB, and the uploads that stalled).
            continue
        if t.local == paths.ROOT / "web":
            # The page goes last, so it never names a stamped script that isn't uploaded yet.
            web = stamped_web()
            try:
                _cp(sorted(str(p) for p in web.iterdir() if p.name != "index.html"), t)  # folders too (web/_config)
                _cp([str(web / "index.html")], t)
            finally:
                shutil.rmtree(web)
        elif t.files:
            _cp(sorted(str(p) for p in t.local.glob(t.files)), t)
        else:
            _rsync(str(t.local), t.remote, t.push_flags, t.exclude)


def _cp(srcs: list[str], t: Tree) -> None:
    cmd = [_gcloud(), "storage", "cp", "--recursive", *t.push_flags, *srcs, t.remote]
    print("  gcloud " + " ".join(cmd[1:3]) + f" ... ({len(srcs)} files) -> {t.remote}", flush=True)
    run_watched(cmd)   # raises unless it finished, so push() uploads index.html only after the rest


def stamped_web() -> Path:
    """A temporary copy of web/ whose index.html loads `app.js?v=<content hash>` and `styles.css?v=<content hash>`.
    nginx caches any ?v= request for a year and the page itself for 60 seconds (web/_config/nginx.conf), so a push
    reaches visitors within a minute without purging the CDN, and a page never runs another version's script.
    The caller removes the copy."""
    out = Path(tempfile.mkdtemp(prefix="web-"))
    shutil.copytree(paths.ROOT / "web", out, dirs_exist_ok=True)
    page = out / "index.html"
    html = page.read_text()
    for name in ("app.js", "styles.css"):
        digest = hashlib.sha256((out / name).read_bytes()).hexdigest()[:12]
        if html.count(f'"{name}"') != 1:
            raise SystemExit(f"push refused: web/index.html must load \"{name}\" exactly once (it is stamped with ?v=)")
        html = html.replace(f'"{name}"', f'"{name}?v={digest}"')
    page.write_text(html)
    sitemap.write(out / "sitemap.xml")  # lastmod = the data's build date (meta.json), whatever the committed copy says
    return out


def stage(metro_id: str, push: bool) -> None:
    """Share one region's staged data between machines (data/staged/{region} <-> the staged bucket's {region}/ prefix).

    A machine that collected only some regions uses this rather than `push`, whose mirror would delete the other regions from
    the bucket. The machine that builds runs `pull` first to gather every region, then build, qa and push."""
    b = yaml.safe_load((paths.CONFIG / "gcp.yaml").read_text())["buckets"]
    local, remote = paths.ensure(paths.STAGED / metro_id), f"gs://{b['staged']}/{metro_id}"
    derived = (r"(.*/)?(rates|_build/svc|_build/zip3)/.*",)   # paths here are relative to the region's folder
    if push:
        _rsync(str(local), remote, MIRROR, derived)
    else:
        _rsync(remote, str(local), (), derived)


def prune() -> None:
    """Delete the loose price shards the site used before packs. Run only after the packed site is
    live and checked: a page still running the old app would lose its data."""
    b = yaml.safe_load((paths.CONFIG / "gcp.yaml").read_text())["buckets"]
    for prefix in ("code", "service"):
        cmd = [_gcloud(), "storage", "rm", "--recursive", f"gs://{b['site']}/data/{prefix}"]
        print("  gcloud " + " ".join(cmd[1:]), flush=True)
        subprocess.run(cmd, check=False)  # absent after the first prune


def pull() -> None:
    for t in trees():
        if t.pull:
            paths.ensure(t.local)
            _rsync(t.remote, str(t.local), t.pull_flags, t.exclude)
