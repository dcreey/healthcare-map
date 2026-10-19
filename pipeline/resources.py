"""Memory and concurrency limits for the pipeline, so a run can never take the machine's RAM.

Every DuckDB connection gets a share of physical memory instead of a fixed number of GB (the old fixed limits, 12 GB for
`build`, 10 GB for `qa`, 4 workers x 3 GB for `ingest`, added up to more than a 17 GB laptop has, and DuckDB spills to
disk at its limit, not before). Only one memory-heavy pipeline run may go at a time (a lock file): a second one exits
instead of competing with the first.
"""

import fcntl
import os
import sys
from contextlib import contextmanager

from . import paths

RAM = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
# Shares of physical RAM. The sum for one run stays under half, leaving the rest for the OS, the browser and the editor.
BUILD_SHARE = 0.35
QA_SHARE = 0.25
INGEST_SHARE = 0.30   # divided among the ingest workers


def gb(share: float, minimum: float = 1.0) -> str:
    return f"{max(minimum, share * RAM / 1e9):.1f}GB"


@contextmanager
def single_heavy_run(name: str):
    """Hold data/.pipeline.lock while a memory-heavy step runs; a second run exits with a message."""
    paths.DATA.mkdir(parents=True, exist_ok=True)
    f = open(paths.DATA / ".pipeline.lock", "a+")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.seek(0)
        holder = f.read().strip()
        if os.environ.get("PIPELINE_ALONGSIDE_INGEST") and ": ingest" in holder:
            # An ingest waiting on slow downloads uses little memory; its share (INGEST_SHARE) and this step's together fit in RAM.
            yield
            return
        f.seek(0)
        raise SystemExit(f"another memory-heavy pipeline run is in progress ({f.read().strip() or 'unknown'}); "
                         f"wait for it to finish rather than run '{name}' alongside it")
    f.seek(0)
    f.truncate()
    f.write(f"pid {os.getpid()}: {name}")
    f.flush()
    try:
        yield
    finally:
        fcntl.flock(f, fcntl.LOCK_UN)
        f.close()
