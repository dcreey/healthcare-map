"""`pipeline push`: unchanged raw files keep their mtime (so rsync skips them), and a stalled gcloud is killed and retried.
Run: uv run python -m unittest discover -s tests"""

import gzip
import io
import os
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from pipeline import files, ingest, storage


class _Out(io.StringIO):
    """Captures what run_watched prints, including gcloud's output passed through sys.stdout.buffer."""
    def __init__(self):
        super().__init__()
        self.buffer = io.BytesIO()


class KeepUnchangedTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.dest = self.dir / "f.csv"
        self.dest.write_bytes(b"a,b\n1,2\n")
        os.utime(self.dest, (1_000_000, 1_000_000))

    def leftovers(self):
        return [p.name for p in self.dir.iterdir() if p.name.endswith(files.TMP_SUFFIX)]

    def test_unchanged_rewrite_keeps_mtime(self):
        self.assertFalse(files.write_bytes(self.dest, b"a,b\n1,2\n"))
        self.assertEqual(self.dest.stat().st_mtime, 1_000_000)
        with files.atomic_open(self.dest) as f:
            f.write(b"a,b\n1,2\n")
        src = self.dir / "src"
        src.write_bytes(b"a,b\n1,2\n")
        self.assertFalse(files.copy(src, self.dest))
        self.assertEqual(self.dest.stat().st_mtime, 1_000_000)
        self.assertEqual(self.leftovers(), [])

    def test_changed_file_is_replaced(self):
        self.assertTrue(files.write_bytes(self.dest, b"a,b\n1,3\n"))   # same size, different bytes
        self.assertEqual(self.dest.read_bytes(), b"a,b\n1,3\n")
        self.assertNotEqual(self.dest.stat().st_mtime, 1_000_000)
        self.assertEqual(self.leftovers(), [])

    def test_failed_write_keeps_the_old_file(self):
        with self.assertRaises(RuntimeError), files.atomic_open(self.dest) as f:
            f.write(b"half")
            raise RuntimeError
        self.assertEqual(self.dest.read_bytes(), b"a,b\n1,2\n")
        self.assertEqual(self.leftovers(), [])

    def test_download_unwraps_gzip_and_keeps_unchanged_payload(self):
        manual = self.dir / "raw" / "manual"
        manual.mkdir(parents=True)
        (manual / "x.csv.gz").write_bytes(gzip.compress(b"a,b\n1,2\n"))
        work = self.dir / "work"
        work.mkdir()
        with mock.patch.object(ingest.paths, "RAW", self.dir / "raw"):
            plain, _ = ingest.download("manual:x.csv.gz", work)
            os.utime(plain, (1_000_000, 1_000_000))
            plain, _ = ingest.download("manual:x.csv.gz", work)
        self.assertEqual(plain.read_bytes(), b"a,b\n1,2\n")
        self.assertEqual(plain.stat().st_mtime, 1_000_000)
        self.assertEqual(sorted(p.name for p in work.iterdir()), ["payload"])


class StallWatchdogTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())

    def script(self, body: str) -> list[str]:
        path = self.dir / "fake_gcloud.sh"
        path.write_text("#!/bin/sh\n" + body)
        return ["/bin/sh", str(path)]

    def run_watched(self, cmd, **kw):
        out = _Out()
        with redirect_stdout(out):
            storage.run_watched(cmd, **kw)
        return out.getvalue() + out.buffer.getvalue().decode()

    def test_hung_command_is_killed_with_its_workers_and_retried(self):
        tries = self.dir / "tries"
        workers = self.dir / "workers"
        # Hangs silently the first two times (with a worker process, like gcloud's), succeeds the third.
        cmd = self.script(f"""echo x >> {tries}
if [ $(wc -l < {tries}) -ge 3 ]; then echo done; exit 0; fi
sleep 60 & echo $! >> {workers}
sleep 60
""")
        start = time.monotonic()
        with mock.patch.object(storage, "_group_cpu", return_value=0.0):
            printed = self.run_watched(cmd, stall=0.5, tries=3)
        self.assertLess(time.monotonic() - start, 20)
        self.assertEqual(len(tries.read_text().split()), 3)
        self.assertIn("attempt 1 of 3", printed)
        self.assertIn("done", printed)
        for pid in workers.read_text().split():
            with self.assertRaises(ProcessLookupError, msg="worker left running"):
                os.kill(int(pid), 0)

    def test_gives_up_after_three_stalls(self):
        with mock.patch.object(storage, "_group_cpu", return_value=0.0), self.assertRaises(SystemExit):
            self.run_watched(self.script("sleep 60\n"), stall=0.3, tries=3)

    def test_steady_output_is_not_a_stall(self):
        cmd = self.script("for i in 1 2 3 4 5 6 7 8; do echo $i; sleep 0.2; done\n")
        with mock.patch.object(storage, "_group_cpu", return_value=0.0):
            printed = self.run_watched(cmd, stall=0.6, tries=1)
        self.assertIn("8", printed)

    def test_failure_is_not_retried(self):
        tries = self.dir / "tries"
        with self.assertRaises(storage.subprocess.CalledProcessError):
            self.run_watched(self.script(f"echo x >> {tries}; exit 3\n"), stall=5, tries=3)
        self.assertEqual(len(tries.read_text().split()), 1)

    def test_raw_scratch_is_not_uploaded(self):
        import re
        pattern = re.compile(storage.RAW_SCRATCH[0])
        for path in ("illinois/mrf/abc/.payload.x1.part", "illinois/mrf/abc/duckdb_tmp/t.tmp", "illinois/mrf/_tmp/a"):
            self.assertTrue(pattern.match(path), path)
        for path in ("illinois/mrf/abc/payload", "illinois/mrf/abc/ready.json", "manual/1_x.csv", "cms/a.partial.csv"):
            self.assertFalse(pattern.match(path), path)

    def test_group_cpu_reads_ps(self):
        self.assertGreaterEqual(storage._group_cpu(os.getpgid(0)), 0.0)


if __name__ == "__main__":
    unittest.main()
