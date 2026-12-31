"""Optional CMS Hospital Price Transparency validator (`@cmsgov/hpt-validator-cli`)."""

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
    try:
        with path.open("rb") as f:
            head = f.read(8192).decode("utf-8", errors="ignore")
    except OSError:
        return None, "v3.0"
    raw = None
    if fmt == "json":
        if m := re.search(r'"version"\s*:\s*"([0-9]+\.[0-9]+(?:\.[0-9]+)?)', head, re.I):
            raw = m.group(1)
    elif fmt == "csv" and len(lines := head.splitlines()) >= 2:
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
    if fmt not in ("csv", "json") or not (cmd := validator_cmd()):
        return None
    declared, ver = detect_schema_version(path, fmt)
    t0 = time.time()

    def err(msg: str) -> dict:
        return {"schema_version": ver, "declared_version": declared, "error": msg[:180],
                "seconds": round(time.time() - t0, 1)}

    try:
        proc = subprocess.run(
            [*cmd, str(path), ver, "-f", fmt, "-o", "json", "-e", str(error_limit)],
            capture_output=True, text=True, timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return err(f"validator timed out after {timeout}s")
    except OSError as e:
        return err(str(e))

    out = proc.stdout.strip()
    if not out:
        return err(proc.stderr.strip() or f"exit {proc.returncode}")
    try:
        doc = json.loads(out)
    except json.JSONDecodeError as e:
        return err(f"invalid validator JSON: {e}")

    errs, alerts = doc.get("errors") or [], doc.get("alerts") or []
    err_count, alert_count = int(doc.get("errorCount", len(errs))), int(doc.get("alertCount", len(alerts)))
    return {
        "schema_version": ver, "declared_version": declared,
        "valid": bool(doc.get("valid", err_count == 0)),
        "error_count": err_count, "alert_count": alert_count, "errors_truncated": err_count >= error_limit,
        "sample_errors": [{"path": e.get("path"), "message": str(e.get("message", ""))[:180]} for e in errs[:5]],
        "sample_alerts": [{"path": a.get("path"), "message": str(a.get("message", ""))[:180]} for a in alerts[:5]],
        "seconds": round(time.time() - t0, 1),
    }


def audit_raw_dir(raw_dir: Path | None = None, update_meta: bool = False) -> list[tuple[Path, dict | None]]:
    root = raw_dir or (paths.RAW / "manual")
    if not root.exists():
        return []
    results = []
    for f in sorted(root.rglob("*")):
        if not f.is_file() or f.suffix.lower() not in (".csv", ".json") or f.name == "spotcheck_raw_rows.json":
            continue
        res = validate_file(f, "json" if f.suffix.lower() == ".json" else "csv")
        results.append((f, res))
        if update_meta and res is not None:
            from .ingest import file_id
            for meta_file in paths.STAGED.glob(f"*/charges/{file_id(f'manual:{f.name}')}.meta.json"):
                meta_file.write_text(json.dumps(json.loads(meta_file.read_text()) | {"cms_validator": res}, indent=1))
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
