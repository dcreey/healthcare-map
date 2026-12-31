"""Memory shares and single-heavy-run lock for pipeline steps."""

import fcntl
import os
from contextlib import contextmanager

from . import paths

RAM = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
BUILD_SHARE, QA_SHARE, INGEST_SHARE = 0.35, 0.25, 0.30


def gb(share: float, minimum: float = 1.0) -> str:
    return f"{max(minimum, share * RAM / 1e9):.1f}GB"


@contextmanager
def single_heavy_run(name: str):
    paths.DATA.mkdir(parents=True, exist_ok=True)
    f = open(paths.DATA / ".pipeline.lock", "a+")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.seek(0)
        holder = f.read().strip()
        f.close()
        if os.environ.get("PIPELINE_ALONGSIDE_INGEST") and ": ingest" in holder:
            yield
            return
        raise SystemExit(f"another memory-heavy pipeline run is in progress ({holder or 'unknown'}); "
                         f"wait for it to finish rather than run '{name}' alongside it")
    try:
        f.seek(0)
        f.truncate()
        f.write(f"pid {os.getpid()}: {name}")
        f.flush()
        yield
    finally:
        fcntl.flock(f, fcntl.LOCK_UN)
        f.close()
