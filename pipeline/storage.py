"""Sync pipeline data and web assets with GCS buckets."""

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


MIRROR = ["--delete-unmatched-destination-objects"]
FOREVER = ["--cache-control", "public, max-age=31536000, immutable"]
LONG = ["--cache-control", "public, max-age=300, s-maxage=31536000"]
MAX_FILE = 128 * 1024 * 1024  # CDN cacheable file size ceiling; split larger outputs
STAGED_DERIVED = (r"(.*/)?([^/]+/rates/.*|_build/(svc|zip3)/.*)",)  # single regex: gcloud keeps only last --exclude
RAW_SCRATCH = (rf"(.*/)?((duckdb_tmp|_tmp)/.*|[^/]*\{files.TMP_SUFFIX}$)",)


@dataclass
class Tree:
    local: Path
    remote: str
    push_flags: list[str]
    pull: bool = True
    pull_flags: tuple[str, ...] = ()
    files: str | None = None
    exclude: tuple[str, ...] = ()


def _buckets() -> dict[str, str]:
    return yaml.safe_load((paths.CONFIG / "gcp.yaml").read_text())["buckets"]


def trees() -> list[Tree]:
    """Publish order: assets and packs before manifests and index.html."""
    b = _buckets()
    site = f"gs://{b['site']}"
    return [
        Tree(paths.STAGED, f"gs://{b['staged']}", MIRROR, exclude=STAGED_DERIVED),
        Tree(paths.RAW, f"gs://{b['raw']}", [], pull=False, exclude=RAW_SCRATCH),
        Tree(paths.OUT / "pack", f"{site}/pack", [*MIRROR, *FOREVER], pull=False),
        Tree(paths.OUT / "data", f"{site}/data/", LONG, pull=False, files="*.json"),
        Tree(paths.OUT / "_basemap" / "tiles", f"{site}/basemap/tiles", [*MIRROR, *FOREVER], pull=False),
        Tree(paths.OUT / "_basemap" / "assets", f"{site}/basemap/assets", [*MIRROR, *LONG], pull=False),
        Tree(paths.OUT / "_basemap", f"{site}/basemap/", LONG, pull=False, files="usa.json"),
        Tree(paths.OUT / "manifest", f"{site}/manifest", [*MIRROR, *LONG], pull=False),
        Tree(paths.ROOT / "web", f"{site}/", LONG, pull=False, files="*"),
    ]


def _rsync(src: str, dst: str, flags: list[str] | tuple[str, ...], exclude: tuple[str, ...] = ()) -> None:
    cmd = [_gcloud(), "storage", "rsync", "--recursive", "--gzip-in-flight-all", *flags, *(f"--exclude={x}" for x in exclude), src, dst]
    print("  gcloud " + " ".join(cmd[1:]), flush=True)
    run_watched(cmd)


STALL_SECONDS = 5 * 60
TRIES = 3
MIN_CPU_SECONDS = 0.5


def run_watched(cmd: list[str], stall: float = STALL_SECONDS, tries: int = TRIES) -> None:
    for attempt in range(1, tries + 1):
        if _run_once(cmd, stall):
            return
        more = "trying again" if attempt < tries else "giving up"
        print(f"  gcloud made no progress for {stall / 60:g} minutes (attempt {attempt} of {tries}); killed it, {more}", flush=True)
    raise SystemExit(f"push stopped: gcloud stalled {tries} times (network down or changed?). Nothing after this step was "
                     f"uploaded; run the same command again when the network is back: {' '.join(cmd[1:4])} ...")


def _run_once(cmd: list[str], stall: float) -> bool:
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
    last = [time.monotonic()]

    def pump() -> None:
        prev = b""
        while chunk := proc.stdout.read1(1 << 16):
            sys.stdout.buffer.write(chunk)
            sys.stdout.flush()
            if chunk != prev:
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
    except BaseException:
        _kill_group(proc)
        raise
    finally:
        reader.join(5)
        proc.stdout.close()
    if proc.returncode:
        raise subprocess.CalledProcessError(proc.returncode, cmd)
    return True


def _group_cpu(pgid: int) -> float:
    try:
        out = subprocess.run(["ps", "-A", "-o", "pgid=", "-o", "time="], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return 0.0
    total = 0.0
    for line in out.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[0] == str(pgid):
            days, _, clock = parts[1].rpartition("-")
            secs = 0.0
            for p in clock.split(":"):
                secs = secs * 60 + float(p)
            total += secs + int(days or 0) * 86400
    return total


def _kill_group(proc: subprocess.Popen) -> None:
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
    site = _buckets()["site"]
    big = []
    for t in trees():
        if not t.remote.startswith(f"gs://{site}") or not t.local.exists():
            continue
        entries = t.local.glob(t.files) if t.files else t.local.rglob("*")
        big += [f"{p} ({p.stat().st_size / 2**20:,.0f} MiB)" for p in entries if p.is_file() and p.stat().st_size > MAX_FILE]
    if big:
        raise SystemExit(f"push refused: site files over {MAX_FILE // 2**20} MiB (split them; see basemap.py):\n  " + "\n  ".join(big))


def push(web: bool = True) -> None:
    qa_gate()
    size_gate()
    for t in trees():
        if not (t.local.exists() and any(t.local.iterdir())) or t.local == paths.RAW or (not web and t.local == paths.ROOT / "web"):
            continue
        if t.local == paths.ROOT / "web":
            stamped = stamped_web()
            try:
                _cp(sorted(str(p) for p in stamped.iterdir() if p.name != "index.html"), t)
                _cp([str(stamped / "index.html")], t)
            finally:
                shutil.rmtree(stamped)
        elif t.files:
            _cp(sorted(str(p) for p in t.local.glob(t.files)), t)
        else:
            _rsync(str(t.local), t.remote, t.push_flags, t.exclude)


def _cp(srcs: list[str], t: Tree) -> None:
    cmd = [_gcloud(), "storage", "cp", "--recursive", *t.push_flags, *srcs, t.remote]
    print("  gcloud " + " ".join(cmd[1:3]) + f" ... ({len(srcs)} files) -> {t.remote}", flush=True)
    run_watched(cmd)


def stamped_web() -> Path:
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
    sitemap.write(out / "sitemap.xml")
    return out


def stage(metro_id: str, push: bool) -> None:
    b = _buckets()
    local, remote = paths.ensure(paths.STAGED / metro_id), f"gs://{b['staged']}/{metro_id}"
    derived = (r"(.*/)?(rates|_build/svc|_build/zip3)/.*",)
    _rsync(str(local), remote, MIRROR, derived) if push else _rsync(remote, str(local), (), derived)


def prune() -> None:
    b = _buckets()
    for prefix in ("code", "service"):
        cmd = [_gcloud(), "storage", "rm", "--recursive", f"gs://{b['site']}/data/{prefix}"]
        print("  gcloud " + " ".join(cmd[1:]), flush=True)
        subprocess.run(cmd, check=False)


def pull() -> None:
    for t in trees():
        if t.pull:
            paths.ensure(t.local)
            _rsync(t.remote, str(t.local), t.pull_flags, t.exclude)
