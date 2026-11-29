from __future__ import annotations

import json

import pytest

from forgepulse_api.services.case_loader import CaseValidationError, validate_case_directory
from forgepulse_api.services.diagnosis import build_diagnosis


INCOMPLETE_CASE = "coating_line_incomplete_evidence_004"
CONFLICT_CASE = "coating_line_conflicting_evidence_005"


def write_minimal_case(tmp_path, *, sensor_timestamp: str = "2026-01-01T00:00:00+08:00"):
    manifest = {
        "case_id": "temporary_validation_case",
        "title": "Temporary validation case",
        "industry": "battery manufacturing",
        "line": "test line",
        "station": "test station",
        "incident_window": {
            "start": "2026-01-01T00:00:00+08:00",
            "end": "2026-01-01T00:10:00+08:00",
        },
        "expected_sensor_fields": ["timestamp", "dryer_zone_2_temp_c"],
        "files": {
            "sensors": "sensor.csv",
            "alarms": "alarms.csv",
            "sop": "sop.md",
            "maintenance_records": "maintenance.md",
        },
    }
    (tmp_path / "case_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    (tmp_path / "sensor.csv").write_text(
        f"timestamp,dryer_zone_2_temp_c\n{sensor_timestamp},89.0\n",
        encoding="utf-8",
    )
    (tmp_path / "alarms.csv").write_text(
        "timestamp,alarm_code,severity,message,status\n"
        "2026-01-01T00:02:00+08:00,DRY-122,major,Deviation,active\n",
        encoding="utf-8",
    )
    (tmp_path / "sop.md").write_text("# SOP\n\n## Check\n\n1. Inspect sensor.\n", encoding="utf-8")
    (tmp_path / "maintenance.md").write_text(
        "# Maintenance\n\n## Record M-2026-001\n\nChecked sensor.\n",
        encoding="utf-8",
    )
    return manifest


def test_validate_case_directory_accepts_valid_case(tmp_path):
    write_minimal_case(tmp_path)
    result = validate_case_directory(tmp_path)
    assert result["valid"] is True
    assert result["errors"] == []


def test_validate_case_directory_rejects_invalid_timestamp(tmp_path):
    write_minimal_case(tmp_path, sensor_timestamp="not-a-timestamp")
    result = validate_case_directory(tmp_path)
    assert result["valid"] is False
    assert any("ISO-8601" in issue for issue in result["errors"])


def test_validate_case_directory_rejects_path_escape(tmp_path):
    manifest = write_minimal_case(tmp_path)
    manifest["files"]["sop"] = "../outside.md"
    (tmp_path / "case_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    result = validate_case_directory(tmp_path)
    assert result["valid"] is False
    assert any("outside the case directory" in issue for issue in result["errors"])


def test_validate_case_directory_rejects_symbolic_links(tmp_path, monkeypatch):
    write_minimal_case(tmp_path)
    linked_file = tmp_path / "linked.txt"
    linked_file.write_text("external content", encoding="utf-8")
    original_is_symlink = type(linked_file).is_symlink
    monkeypatch.setattr(
        type(linked_file),
        "is_symlink",
        lambda self: self.name == "linked.txt" or original_is_symlink(self),
    )

    result = validate_case_directory(tmp_path)

    assert result["valid"] is False
    assert any("symbolic links" in issue for issue in result["errors"])


def test_diagnosis_preserves_structured_case_validation_error(monkeypatch):
    expected = CaseValidationError(["sensor CSV is missing required columns: timestamp"])
    monkeypatch.setattr(
        "forgepulse_api.services.diagnosis.load_case_data",
        lambda _case_id: (_ for _ in ()).throw(expected),
    )

    with pytest.raises(CaseValidationError) as captured:
        build_diagnosis("coating_line_dryer_tension_001")

    assert captured.value.issues == expected.issues


def test_incomplete_case_abstains_and_requests_data():
    diagnosis = build_diagnosis(INCOMPLETE_CASE)
    assert diagnosis.diagnosis_status == "insufficient_evidence"
    assert "dryer_zone_2_temp_c" in diagnosis.data_quality.missing_fields
    assert diagnosis.primary_root_cause.confidence <= 0.49
    assert "collect_data" in {action.type for action in diagnosis.recommended_actions}


def test_conflict_case_requires_verification():
    diagnosis = build_diagnosis(CONFLICT_CASE)
    assert diagnosis.diagnosis_status == "conflicting_evidence"
    assert diagnosis.conflicting_evidence
    assert diagnosis.primary_root_cause.confidence <= 0.59
    assert "verify" in {action.type for action in diagnosis.recommended_actions}


def test_diagnosis_output_is_deterministic():
    first = build_diagnosis("coating_line_dryer_tension_001").model_dump(mode="json")
    second = build_diagnosis("coating_line_dryer_tension_001").model_dump(mode="json")
    assert first == second


def test_empty_critical_column_and_outside_incident_evidence(tmp_path, monkeypatch):
    from forgepulse_api.services import case_loader

    directory = tmp_path / "example"
    directory.mkdir()
    manifest = write_minimal_case(directory)
    manifest["critical_evidence_fields"] = ["dryer_zone_2_temp_c"]
    (directory / "case_manifest.json").write_text(json.dumps(manifest))
    (directory / "sensor.csv").write_text(
        "timestamp,dryer_zone_2_temp_c\n"
        "2025-12-31T23:59:00+08:00,110\n"
        "2026-01-01T00:00:00+08:00,\n"
    )
    monkeypatch.setattr(case_loader, "SAMPLE_ROOT", tmp_path)
    case_loader.reset_case_cache()
    diagnosis = build_diagnosis(manifest["case_id"], reasoning="off")
    assert diagnosis.data_quality.missing_fields == ["dryer_zone_2_temp_c"]
    assert diagnosis.data_quality.sensor_rows == 1
    assert diagnosis.data_quality.completeness_score == 0.5
    assert diagnosis.diagnosis_status == "insufficient_evidence"
    assert all(item.field is None for item in diagnosis.evidence)


def test_timeline_each_sensor_event_references_its_own_measurement():
    diagnosis = build_diagnosis("coating_line_airflow_002", reasoning="off")
    evidence = {item.id: item for item in diagnosis.evidence}
    for event in diagnosis.timeline:
        [evidence_id] = event.evidence_ids
        record = evidence[evidence_id]
        assert record.timestamp == event.timestamp
        if record.field:
            assert event.title.startswith(record.field + " ")


def test_import_preserves_original_on_failure_or_self_replacement(tmp_path, monkeypatch):
    from forgepulse_api.services import case_loader

    registry = tmp_path / "registry"
    registry.mkdir()
    original = registry / "old-folder-name"
    original.mkdir()
    manifest = write_minimal_case(original)
    external = tmp_path / "new"
    external.mkdir()
    write_minimal_case(external)
    monkeypatch.setattr(case_loader, "SAMPLE_ROOT", registry)
    assert case_loader.import_case_directory(original, replace=True) == manifest["case_id"]
    with pytest.raises(FileExistsError):
        case_loader.import_case_directory(external)

    def fail_copy(*args, **kwargs):
        raise OSError("simulated full disk")

    monkeypatch.setattr(case_loader.shutil, "copytree", fail_copy)
    with pytest.raises(OSError, match="full disk"):
        case_loader.import_case_directory(external, replace=True)
    assert case_loader.load_case_manifest(manifest["case_id"]) == manifest
    assert list(registry.iterdir()) == [original]


@pytest.mark.parametrize("defect", ["manifest", "timezone", "fields", "csv", "document"])
def test_validation_returns_issues_for_malformed_inputs(tmp_path, defect):
    manifest = write_minimal_case(tmp_path)
    if defect == "manifest":
        manifest = []
    elif defect == "timezone":
        manifest["incident_window"]["end"] = "2026-01-01T00:10:00"
    elif defect == "fields":
        manifest["expected_sensor_fields"] = [None]
    elif defect == "csv":
        (tmp_path / "sensor.csv").write_text("timestamp,temp\n2026-01-01T00:00:00+08:00,89,extra\n")
    else:
        (tmp_path / "sop.md").write_bytes(b"\xff")
    (tmp_path / "case_manifest.json").write_text(json.dumps(manifest))
    assert not validate_case_directory(tmp_path)["valid"]


def test_sensor_drift_requires_consecutive_readings_and_correlation_requires_overlap():
    from forgepulse_api.services.sensor_analyzer import analyze_sensor_data

    rows = [
        {"timestamp": str(i), "dryer_zone_2_temp_c": z, "thickness_um": t}
        for i, (z, t) in enumerate([("99", "100"), ("", ""), ("85", "100"), ("89", "108")])
    ]
    results = analyze_sensor_data(rows)
    assert all(item["type"] == "threshold_violation" for item in results["anomalies"])
    assert results["correlated_findings"] == []


def test_invalid_key_config_is_rejected_without_exposing_key(monkeypatch):
    from forgepulse_api.security import is_open_mode

    monkeypatch.setenv("FORGEPULSE_API_KEYS", "fixture-without-role")
    with pytest.raises(ValueError) as error:
        is_open_mode()
    assert "fixture-without-role" not in str(error.value)
