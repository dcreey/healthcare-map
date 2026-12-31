"""Atomic file writes that preserve mtime when bytes are unchanged."""

import contextlib
import hashlib
import os
import shutil
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import BinaryIO

TMP_SUFFIX = ".part"


def tmp_path(dest: Path) -> Path:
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
    tmp = tmp_path(dest)
    try:
        with tmp.open("wb") as f:
            yield f
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    replace_if_changed(tmp, dest)


def _stage_replace(dest: Path, writer) -> bool:
    tmp = tmp_path(dest)
    try:
        writer(tmp)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return replace_if_changed(tmp, dest)


def write_bytes(dest: Path, data: bytes) -> bool:
    return _stage_replace(dest, lambda tmp: tmp.write_bytes(data))


def copy(src: Path, dest: Path) -> bool:
    return _stage_replace(dest, lambda tmp: shutil.copyfile(src, tmp))
