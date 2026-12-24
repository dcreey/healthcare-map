"""Write files so that an unchanged one keeps its modification time.

`pipeline push` uploads data/raw with `gcloud storage rsync`, which decides what to upload by size and modification time
(storage.py). A re-download whose bytes match the copy on disk would get a new mtime and be uploaded again, gigabytes for
nothing. So every write under data/raw goes to a temporary file in the same folder first; if the result is byte-identical
to the existing file (same size, then same hash), the existing file and its mtime are kept, and otherwise the temporary
file replaces it atomically (a crash never leaves a half-written file under the real name).
"""

import contextlib
import hashlib
import os
import shutil
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import BinaryIO

TMP_SUFFIX = ".part"   # storage.py keeps leftovers of a crash out of the raw bucket by this suffix


def tmp_path(dest: Path) -> Path:
    """A new, empty temporary file next to `dest` (same filesystem, so the final rename is atomic)."""
    fd, name = tempfile.mkstemp(dir=dest.parent, prefix=f".{dest.name}.", suffix=TMP_SUFFIX)
    os.close(fd)
    return Path(name)


def _digest(path: Path) -> bytes:
    h = hashlib.blake2b()
    with path.open("rb") as f:
        while chunk := f.read(1 << 22):
            h.update(chunk)
    return h.digest()


def same_bytes(a: Path, b: Path) -> bool:
    return a.stat().st_size == b.stat().st_size and _digest(a) == _digest(b)


def replace_if_changed(tmp: Path, dest: Path) -> bool:
    """Move `tmp` onto `dest` unless `dest` already has the same bytes, in which case `tmp` is deleted and `dest` (with its
    modification time) is kept. Returns True if `dest` changed."""
    try:
        if dest.is_file() and same_bytes(tmp, dest):
            tmp.unlink()
            return False
        os.replace(tmp, dest)
        return True
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


@contextlib.contextmanager
def atomic_open(dest: Path) -> Iterator[BinaryIO]:
    """Open a temporary file for writing; on success it replaces `dest` if its bytes differ (see replace_if_changed)."""
    tmp = tmp_path(dest)
    try:
        with tmp.open("wb") as f:
            yield f
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    replace_if_changed(tmp, dest)


def write_bytes(dest: Path, data: bytes) -> bool:
    """Write `data` to `dest`; returns True if `dest` changed."""
    tmp = tmp_path(dest)
    try:
        tmp.write_bytes(data)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return replace_if_changed(tmp, dest)


def copy(src: Path, dest: Path) -> bool:
    """Copy `src` to `dest`; returns True if `dest` changed."""
    tmp = tmp_path(dest)
    try:
        shutil.copyfile(src, tmp)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return replace_if_changed(tmp, dest)
