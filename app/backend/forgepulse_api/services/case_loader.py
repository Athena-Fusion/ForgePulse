"""Case loader – reads case_manifest, sensor CSV, alarm CSV, SOP and maintenance records."""

from __future__ import annotations

import csv
import json
import math
import re
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[4]
SAMPLE_ROOT = PROJECT_ROOT / "data" / "samples"

# Cache: case_id -> directory Path
_case_dir_cache: tuple[Path, int, dict[str, Path]] | None = None

SENSOR_REQUIRED_BASE = {"timestamp"}
ALARM_REQUIRED_FIELDS = {"timestamp", "alarm_code", "severity", "message", "status"}
CASE_ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{2,79}$")


class CaseValidationError(ValueError):
    """Raised when a case cannot be safely loaded."""

    def __init__(self, issues: list[str]):
        self.issues = issues
        super().__init__("; ".join(issues))


def reset_case_cache() -> None:
    """Clear the manifest-to-directory cache after importing a case."""
    global _case_dir_cache
    _case_dir_cache = None


def _parse_iso_timestamp(value: str, label: str, issues: list[str]) -> datetime | None:
    try:
        return datetime.fromisoformat(value)
    except (TypeError, ValueError):
        issues.append(f"{label} must be an ISO-8601 timestamp: {value!r}")
        return None


def _resolve_case_file(case_dir: Path, filename: str, label: str, issues: list[str]) -> Path | None:
    if not isinstance(filename, str) or not filename.strip():
        issues.append(f"{label} must reference a non-empty relative path")
        return None
    candidate = (case_dir / filename).resolve()
    case_root = case_dir.resolve()
    if candidate != case_root and case_root not in candidate.parents:
        issues.append(f"{label} points outside the case directory: {filename}")
        return None
    if not candidate.is_file():
        issues.append(f"{label} references a missing file: {filename}")
        return None
    return candidate


def _read_csv(path: Path, label: str, issues: list[str]) -> tuple[list[dict[str, str]], list[str]]:
    try:
        with open(path, encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            fields = list(reader.fieldnames or [])
            rows = [dict(row) for row in reader]
    except (OSError, UnicodeError, csv.Error) as exc:
        issues.append(f"{label} could not be read: {exc}")
        return [], []
    for index, row in enumerate(rows, 2):
        if None in row or None in row.values():
            issues.append(f"{label} row {index} has a different number of fields than the header")
    if len(set(fields)) != len(fields):
        issues.append(f"{label} contains duplicate columns")
    if not fields:
        issues.append(f"{label} has no header row")
    if not rows:
        issues.append(f"{label} has no data rows")
    return rows, fields


def _read_case_directory(case_dir: Path, data: dict | None = None) -> dict[str, Any]:
    """Validate a case directory without registering or diagnosing it."""
    case_dir = case_dir.resolve()
    errors: list[str] = []
    warnings: list[str] = []
    manifest_path = case_dir / "case_manifest.json"

    try:
        linked_entries = sorted(
            str(path.relative_to(case_dir))
            for path in case_dir.rglob("*")
            if path.is_symlink()
        )
    except OSError as exc:
        return {"valid": False, "errors": [f"case directory could not be inspected: {exc}"], "warnings": []}
    if linked_entries:
        errors.append(
            "case directory must not contain symbolic links: "
            + ", ".join(linked_entries)
        )
        return {"valid": False, "errors": errors, "warnings": []}

    if not manifest_path.is_file():
        errors.append("case_manifest.json is missing")
        return {"valid": False, "errors": errors, "warnings": []}

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        return {"valid": False, "errors": [f"case_manifest.json is invalid: {exc}"], "warnings": []}

    if not isinstance(manifest, dict):
        return {"valid": False, "errors": ["case_manifest.json must contain an object"], "warnings": []}
    for key in ("title", "industry", "line", "station"):
        if not isinstance(manifest.get(key), str) or not manifest[key].strip():
            errors.append(f"{key} must be a non-empty string")
    for key in ("expected_sensor_fields", "critical_evidence_fields"):
        fields = manifest.get(key, [])
        if not isinstance(fields, list) or any(not isinstance(f, str) or not f.strip() for f in fields):
            return {"valid": False, "errors": [f"{key} must be an array of field names"], "warnings": []}
    if not isinstance(manifest.get("business_context", {}), dict):
        errors.append("business_context must be an object")
    if not isinstance(manifest.get("operator_note", ""), str):
        errors.append("operator_note must be text")

    required_manifest_fields = ["case_id", "title", "industry", "line", "station", "incident_window", "files"]
    for field in required_manifest_fields:
        if field not in manifest:
            errors.append(f"manifest is missing required field: {field}")

    case_id = manifest.get("case_id")
    if not isinstance(case_id, str) or not CASE_ID_PATTERN.fullmatch(case_id):
        errors.append("case_id must contain only lowercase letters, digits, hyphens, or underscores")

    window = manifest.get("incident_window")
    start_dt = end_dt = None
    if not isinstance(window, dict):
        errors.append("incident_window must be an object")
    else:
        start_dt = _parse_iso_timestamp(window.get("start", ""), "incident_window.start", errors)
        end_dt = _parse_iso_timestamp(window.get("end", ""), "incident_window.end", errors)
        if start_dt and end_dt and (start_dt.tzinfo is None) != (end_dt.tzinfo is None):
            errors.append("incident window endpoints must use consistent timezone information")
            end_dt = None
        if start_dt and end_dt and start_dt >= end_dt:
            errors.append("incident_window.start must be earlier than incident_window.end")

    def row_timestamp(row: dict, label: str) -> datetime | None:
        parsed = _parse_iso_timestamp(row.get("timestamp", ""), label, errors)
        if parsed and start_dt and (parsed.tzinfo is None) != (start_dt.tzinfo is None):
            errors.append(f"{label} must use timezone information consistent with the incident window")
            return None
        return parsed

    files = manifest.get("files")
    resolved_files: dict[str, Path] = {}
    if not isinstance(files, dict):
        errors.append("files must be an object")
    else:
        for key in ["sensors", "alarms", "sop", "maintenance_records"]:
            path = _resolve_case_file(case_dir, files.get(key, ""), f"files.{key}", errors)
            if path:
                resolved_files[key] = path

    sensor_rows: list[dict[str, str]] = []
    sensor_fields: list[str] = []
    if "sensors" in resolved_files:
        sensor_rows, sensor_fields = _read_csv(resolved_files["sensors"], "sensor CSV", errors)
        missing_base = sorted(SENSOR_REQUIRED_BASE.difference(sensor_fields))
        if missing_base:
            errors.append(f"sensor CSV is missing required columns: {', '.join(missing_base)}")

        expected_fields = set(manifest.get("expected_sensor_fields", []))
        missing_expected = sorted(expected_fields.difference(sensor_fields))
        if missing_expected:
            warnings.append(f"expected sensor evidence is missing: {', '.join(missing_expected)}")

        timestamps: list[datetime] = []
        for index, row in enumerate(sensor_rows, 2):
            parsed = row_timestamp(row, f"sensor row {index} timestamp")
            if parsed:
                timestamps.append(parsed)
            for field, raw_value in row.items():
                if field == "timestamp" or raw_value in (None, ""):
                    continue
                try:
                    value = float(raw_value)
                    if not math.isfinite(value):
                        raise ValueError
                except (TypeError, ValueError):
                    errors.append(f"sensor row {index} field {field} must be a finite number")
        if start_dt and timestamps != sorted(timestamps):
            errors.append("sensor timestamps must be sorted in ascending order")
        if len(timestamps) != len(set(timestamps)):
            errors.append("sensor timestamps must not contain duplicates")

    alarm_rows: list[dict[str, str]] = []
    alarm_fields: list[str] = []
    if "alarms" in resolved_files:
        alarm_rows, alarm_fields = _read_csv(resolved_files["alarms"], "alarm CSV", errors)
        missing_alarm = sorted(ALARM_REQUIRED_FIELDS.difference(alarm_fields))
        if missing_alarm:
            errors.append(f"alarm CSV is missing required columns: {', '.join(missing_alarm)}")
        alarm_timestamps: list[datetime] = []
        for index, row in enumerate(alarm_rows, 2):
            parsed = row_timestamp(row, f"alarm row {index} timestamp")
            if parsed:
                alarm_timestamps.append(parsed)
                if start_dt and end_dt and not (start_dt <= parsed <= end_dt):
                    warnings.append(f"alarm row {index} is outside the incident window")
            if not (row.get("alarm_code") or "").strip():
                errors.append(f"alarm row {index} has an empty alarm_code")
        if start_dt and alarm_timestamps != sorted(alarm_timestamps):
            errors.append("alarm timestamps must be sorted in ascending order")

    documents = {}
    for key in ("sop", "maintenance_records"):
        path = resolved_files.get(key)
        if path:
            try:
                documents[key] = path.read_text(encoding="utf-8")
            except (OSError, UnicodeError) as exc:
                errors.append(f"{key} could not be read: {exc}")
                continue
            if not documents[key].strip():
                warnings.append(f"{key} document is empty")

    if data is not None and not errors:
        data.update(manifest=manifest, sensor_rows=sensor_rows, alarm_rows=alarm_rows,
                    sop_text=documents["sop"], maintenance_text=documents["maintenance_records"])

    return {
        "valid": not errors,
        "errors": errors,
        "warnings": list(dict.fromkeys(warnings)),
        "manifest": manifest,
        "sensor_rows": len(sensor_rows),
        "alarm_rows": len(alarm_rows),
        "sensor_fields": sensor_fields,
        "alarm_fields": alarm_fields,
    }


def validate_case_directory(case_dir: Path) -> dict[str, Any]:
    return _read_case_directory(case_dir)


def import_case_directory(source_dir: Path, replace: bool = False) -> str:
    """Validate and copy a case directory into the local sample registry."""
    source_dir = source_dir.resolve()
    result = validate_case_directory(source_dir)
    if not result["valid"]:
        raise CaseValidationError(result["errors"])

    case_id = result["manifest"]["case_id"]
    sample_root = SAMPLE_ROOT.resolve()
    sample_root.mkdir(parents=True, exist_ok=True)
    if source_dir == sample_root or source_dir in sample_root.parents:
        raise CaseValidationError(["source directory contains the case registry"])

    # Reserve this id across CLI processes. The previous copy stays available
    # until the staged files pass validation.
    transaction = sample_root / f".import-{case_id}"
    transaction.mkdir()
    staged = transaction / "new"
    previous = transaction / "previous"
    try:
        reset_case_cache()
        destination = _build_case_dir_cache().get(case_id, sample_root / case_id)
        if destination.exists() and not replace:
            raise FileExistsError(f"Case '{case_id}' already exists")
        if destination == source_dir:
            return case_id
        if destination in source_dir.parents or source_dir in destination.parents:
            raise CaseValidationError(["source and destination directories overlap"])
        if destination.exists() and _build_case_dir_cache().get(case_id) != destination:
            raise FileExistsError(f"Destination already contains an unregistered directory: {destination}")
        shutil.copytree(source_dir, staged, symlinks=True)
        check = validate_case_directory(staged)
        if not check["valid"]:
            raise CaseValidationError(check["errors"])
        if check["manifest"]["case_id"] != case_id:
            raise CaseValidationError(["case id changed during import"])
        if destination.exists():
            destination.rename(previous)
        try:
            staged.rename(destination)
        except OSError:
            if previous.exists():
                previous.rename(destination)
            raise
        if previous.exists():
            shutil.rmtree(previous)
    finally:
        # Retain the backup if restoring it failed.
        if not previous.exists():
            shutil.rmtree(transaction)
        reset_case_cache()
    return case_id


def _build_case_dir_cache() -> dict[str, Path]:
    """Scan SAMPLE_ROOT subdirectories and map case_id -> Path via manifest."""
    global _case_dir_cache
    cache: dict[str, Path] = {}
    if not SAMPLE_ROOT.is_dir():
        return cache
    revision = SAMPLE_ROOT.stat().st_mtime_ns
    if _case_dir_cache is not None and _case_dir_cache[:2] == (SAMPLE_ROOT, revision):
        return _case_dir_cache[2]
    for d in SAMPLE_ROOT.iterdir():
        if d.name.startswith(".import-") or d.is_symlink() or not d.is_dir():
            continue
        manifest_path = d / "case_manifest.json"
        if manifest_path.is_file() and not manifest_path.is_symlink():
            try:
                with open(manifest_path, encoding="utf-8") as f:
                    manifest = json.load(f)
                case_id = manifest.get("case_id") if isinstance(manifest, dict) else None
                if isinstance(case_id, str) and CASE_ID_PATTERN.fullmatch(case_id):
                    cache[case_id] = d
            except (UnicodeError, json.JSONDecodeError, OSError):
                pass
    _case_dir_cache = (SAMPLE_ROOT, revision, cache)
    return cache


def get_case_dir(case_id: str) -> Path:
    """Return the directory for a given case_id, or raise FileNotFoundError."""
    cache = _build_case_dir_cache()
    if case_id not in cache:
        available = ", ".join(sorted(cache.keys())) if cache else "none"
        raise FileNotFoundError(
            f"Case '{case_id}' not found. Available cases: {available}"
        )
    return cache[case_id]


def load_case_data(case_id: str) -> dict[str, Any]:
    """Return the exact data that passed validation in a single read."""
    data = {}
    result = _read_case_directory(get_case_dir(case_id), data)
    if not result["valid"]:
        raise CaseValidationError(result["errors"])
    if data["manifest"]["case_id"] != case_id:
        raise CaseValidationError([f"manifest case_id does not match requested id '{case_id}'"])
    return data


def load_case_manifest(case_id: str) -> dict[str, Any]:
    return load_case_data(case_id)["manifest"]


def load_sensor_readings(case_id: str) -> list[dict[str, str]]:
    return load_case_data(case_id)["sensor_rows"]


def load_alarms(case_id: str) -> list[dict[str, str]]:
    return load_case_data(case_id)["alarm_rows"]


def load_sop(case_id: str) -> str:
    return load_case_data(case_id)["sop_text"]


def load_maintenance_records(case_id: str) -> str:
    return load_case_data(case_id)["maintenance_text"]


def list_available_cases() -> list[str]:
    """Return list of case_ids that have a case_manifest.json."""
    cache = _build_case_dir_cache()
    return sorted(cache.keys())
