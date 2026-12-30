"""Optional CMS Hospital Price Transparency validator (`@cmsgov/hpt-validator-cli`) integration.

Runs CMS's official open-source form-and-manner schema validator against a raw hospital MRF while it is
already on disk during `pipeline ingest` (zero extra bandwidth), saving a compact summary into
`charges/{file_id}.meta.json` under `cms_validator`.

Never fails an ingest: if Node/`@cmsgov/hpt-validator-cli` is unavailable, or the validator times out on
a multi-gigabyte file, ingest continues cleanly.
"""

import csv
import functools
import io
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from . import paths

DEFAULT_ERROR_LIMIT = 25
DEFAULT_TIMEOUT = 120


def detect_schema_version(path: Path, fmt: str) -> tuple[str | None, str]:
    """Read the file header (first 8 KB) and map its declared CMS version to a CLI choice (v2.1, v2.2, v3.0)."""
    try:
        head = path.read_bytes()[:8192].decode("utf-8", errors="ignore")
    except OSError:
        return None, "v3.0"
    raw = None
    if fmt == "json":
        if m := re.search(r'"version"\s*:\s*"([0-9]+\.[0-9]+(?:\.[0-9]+)?)', head, re.I):
            raw = m.group(1)
    elif fmt == "csv":
        lines = head.splitlines()
        if len(lines) >= 2:
            try:
                rows = list(csv.reader(io.StringIO("\n".join(lines[:2]))))
                if len(rows) == 2:
                    for k, v in zip(rows[0], rows[1]):
                        if "version" in k.lower():
                            if m := re.search(r"([0-9]+\.[0-9]+(?:\.[0-9]+)?)", v):
                                raw = m.group(1)
                            break
            except csv.Error:
                pass
    if raw:
        if raw.startswith("3."):
            return raw, "v3.0"
        if raw.startswith(("2.0", "2.1")):
            return raw, "v2.1"
        if raw.startswith("2."):
            return raw, "v2.2"
    return raw, "v3.0"


@functools.lru_cache(maxsize=1)
def validator_cmd() -> list[str] | None:
    """Return the command prefix to run CMS's CLI validator without hitting the network, or None if unavailable."""
    if bin_path := shutil.which("cms-hpt-validator"):
        return [bin_path]
    if npx := shutil.which("npx"):
        try:
            r = subprocess.run([npx, "--no-install", "@cmsgov/hpt-validator-cli", "--version"],
                               capture_output=True, text=True, timeout=15)
            if r.returncode == 0:
                return [npx, "--no-install", "@cmsgov/hpt-validator-cli"]
        except (OSError, subprocess.SubprocessError):
            pass
    return None


def available() -> bool:
    return validator_cmd() is not None


def validate_file(path: Path, fmt: str, error_limit: int = DEFAULT_ERROR_LIMIT, timeout: int = DEFAULT_TIMEOUT) -> dict | None:
    """Validate one plain CSV/JSON MRF with CMS's validator. Returns a compact dict for meta.json, or None if unavailable."""
    if fmt not in ("csv", "json"):
        return None
    cmd = validator_cmd()
    if not cmd:
        return None
    declared, ver = detect_schema_version(path, fmt)
    t0 = time.time()
    try:
        proc = subprocess.run(
            [*cmd, str(path), ver, "-f", fmt, "-o", "json", "-e", str(error_limit)],
            capture_output=True, text=True, timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return {"schema_version": ver, "declared_version": declared, "error": f"validator timed out after {timeout}s",
                "seconds": round(time.time() - t0, 1)}
    except OSError as e:
        return {"schema_version": ver, "declared_version": declared, "error": str(e)[:180],
                "seconds": round(time.time() - t0, 1)}

    dt = round(time.time() - t0, 1)
    out = proc.stdout.strip()
    if not out:
        return {"schema_version": ver, "declared_version": declared,
                "error": (proc.stderr.strip() or f"exit {proc.returncode}")[:180], "seconds": dt}
    try:
        doc = json.loads(out)
    except json.JSONDecodeError as e:
        return {"schema_version": ver, "declared_version": declared, "error": f"invalid validator JSON: {e}", "seconds": dt}

    errs = doc.get("errors") or []
    alerts = doc.get("alerts") or []
    err_count = int(doc.get("errorCount", len(errs)))
    alert_count = int(doc.get("alertCount", len(alerts)))
    return {
        "schema_version": ver,
        "declared_version": declared,
        "valid": bool(doc.get("valid", err_count == 0)),
        "error_count": err_count,
        "alert_count": alert_count,
        "errors_truncated": err_count >= error_limit,
        "sample_errors": [{"path": e.get("path"), "message": str(e.get("message", ""))[:180]} for e in errs[:5]],
        "sample_alerts": [{"path": a.get("path"), "message": str(a.get("message", ""))[:180]} for a in alerts[:5]],
        "seconds": dt,
    }


def audit_raw_dir(raw_dir: Path | None = None, update_meta: bool = False) -> list[tuple[Path, dict | None]]:
    """Audit any raw MRF CSV/JSON files currently on disk (e.g., data/raw/manual/)."""
    root = raw_dir or (paths.RAW / "manual")
    if not root.exists():
        return []
    results = []
    for f in sorted(root.rglob("*")):
        if not f.is_file() or f.suffix.lower() not in (".csv", ".json"):
            continue
        if f.name == "spotcheck_raw_rows.json":
            continue
        fmt = "json" if f.suffix.lower() == ".json" else "csv"
        res = validate_file(f, fmt)
        results.append((f, res))
        if update_meta and res is not None:
            # Update matching staged manual meta.json if present
            from .ingest import file_id
            fid = file_id(f"manual:{f.name}")
            for meta_file in paths.STAGED.glob(f"*/charges/{fid}.meta.json"):
                meta = json.loads(meta_file.read_text())
                meta["cms_validator"] = res
                meta_file.write_text(json.dumps(meta, indent=1))
    return results


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else (paths.RAW / "manual")
    if target.is_file():
        fmt = "json" if target.suffix.lower() == ".json" else "csv"
        print(json.dumps(validate_file(target, fmt), indent=2))
    else:
        for p, r in audit_raw_dir(target, update_meta="--update-meta" in sys.argv):
            status = "ERR" if not r or r.get("error") else ("VALID" if r["valid"] else f"INVALID ({r['error_count']} errors)")
            alerts = r.get("alert_count", 0) if r else 0
            print(f"{p.name}: {status}, {alerts} alerts ({(r or {}).get('seconds', 0)}s)")
