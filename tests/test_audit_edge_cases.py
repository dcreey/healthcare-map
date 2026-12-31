"""Edge-case unit tests for pipeline bug fixes and Rule 37 missing/unreadable handling.

Run: uv run --frozen python -m unittest discover -s tests -p "test_*.py"
"""

import fcntl
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import httpx

from pipeline import cms_validate, medicare, qa, resources


class CmsValidateHeaderReadTest(unittest.TestCase):
    def test_detect_schema_version_reads_only_header_not_whole_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "huge.json"
            path.write_bytes(b'{"hospital_name":"Test","version":"2.2.0","pad":"' + b"x" * 200_000 + b'"}')
            with mock.patch.object(Path, "read_bytes", side_effect=AssertionError("must not read whole file")):
                self.assertEqual(cms_validate.detect_schema_version(path, "json"), ("2.2.0", "v2.2"))

    def test_detect_schema_version_missing_file_returns_none_declared(self):
        missing = Path("/nonexistent/mrf_file.json")
        self.assertEqual(cms_validate.detect_schema_version(missing, "json"), (None, "v3.0"))


class ResourceLockTest(unittest.TestCase):
    def test_single_heavy_run_rejects_concurrent_and_allows_alongside_ingest(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            lock_path = data_dir / ".pipeline.lock"
            with mock.patch.object(resources.paths, "DATA", data_dir):
                with resources.single_heavy_run("build"):
                    self.assertIn(": build", lock_path.read_text())

                # Hold lock externally as "build": second run must exit cleanly.
                with lock_path.open("a+") as holder:
                    fcntl.flock(holder, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    holder.seek(0)
                    holder.truncate()
                    holder.write("pid 99999: build")
                    holder.flush()
                    with self.assertRaises(SystemExit):
                        with resources.single_heavy_run("qa"):
                            pass

                    # Hold lock externally as "ingest" with PIPELINE_ALONGSIDE_INGEST=1: allowed.
                    holder.seek(0)
                    holder.truncate()
                    holder.write("pid 99999: ingest")
                    holder.flush()
                    with mock.patch.dict(os.environ, {"PIPELINE_ALONGSIDE_INGEST": "1"}):
                        entered = False
                        with resources.single_heavy_run("qa"):
                            entered = True
                        self.assertTrue(entered)
                    fcntl.flock(holder, fcntl.LOCK_UN)


class MedicareCatalogEdgeTest(unittest.TestCase):
    def test_latest_csv_raises_when_no_csv_distribution(self):
        payload = {"dataset": [{"title": medicare.DATASET_TITLE, "distribution": [{"mediaType": "application/json"}]}]}

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json=payload)

        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            with self.assertRaises(RuntimeError):
                medicare.latest_csv(client)


class QaMetaChecksTest(unittest.TestCase):
    def test_meta_checks_accept_preloaded_or_disk_metas(self):
        metas = [
            {"file_id": "aaa", "restored_from_backup": True, "last_error": "timeout", "last_updated_on": "2026-01-01"},
            {"file_id": "bbb", "fallback_used": True, "primary_error": "bad json", "format": "csv"},
            {"file_id": "ccc", "cms_validator": {"valid": False, "schema_version": "v3.0", "error_count": 2,
                                                  "alert_count": 1, "sample_errors": [{"message": "missing col"}]}},
            {"file_id": "ddd", "cms_validator": {"valid": True, "schema_version": "v3.0", "error_count": 0, "alert_count": 0}},
        ]
        file_ccns = {"aaa": {"140001"}, "bbb": {"140002"}, "ccc": {"140003"}, "ddd": {"140004"}}
        self.assertEqual([f[0] for f in qa.check_stale(file_ccns, metas=metas)], ["STALE_DATA"])
        self.assertEqual([f[0] for f in qa.check_fallback(file_ccns, metas=metas)], ["FALLBACK_USED"])
        cv_flags, cv_summary = qa.check_cms_validator(file_ccns, metas=metas)
        self.assertEqual([f[0] for f in cv_flags], ["CMS_SCHEMA_INVALID"])
        self.assertEqual(cv_summary, {"checked": 2, "valid": 1, "invalid": 1, "with_alerts": 1})

        # Standalone disk read still matches preloaded results.
        with tempfile.TemporaryDirectory() as tmp:
            charges = Path(tmp) / "illinois" / "charges"
            charges.mkdir(parents=True)
            for m in metas:
                (charges / f"{m['file_id']}.meta.json").write_text(json.dumps(m))
            with mock.patch.object(qa.paths, "STAGED", Path(tmp)):
                self.assertEqual(qa.check_stale(file_ccns), qa.check_stale(file_ccns, metas=metas))
                self.assertEqual(qa.check_fallback(file_ccns), qa.check_fallback(file_ccns, metas=metas))
                self.assertEqual(qa.check_cms_validator(file_ccns), (cv_flags, cv_summary))


if __name__ == "__main__":
    unittest.main()
