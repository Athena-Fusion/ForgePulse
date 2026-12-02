import sqlite3
import csv
import io
import json
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest

from forgepulse_api.services import pilot_store as store
from forgepulse_api import pilot
from forgepulse_api.services.line_mapping import Incident, MappingError, normalize
from forgepulse_api.services.rehearsal import known_rehearsal


@pytest.fixture
def plant(tmp_path, monkeypatch):
    monkeypatch.setenv("FORGEPULSE_PILOT_DB", str(tmp_path / "private.db"))
    return Incident(
        request_id=uuid4(), title="同工位事件", data_source="plant", start="2026-01-01 08:00", end="2026-01-01 08:02",
        sensor_csv="时刻,张力\n2026-01-01 08:01,112", alarm_csv="时刻,编码",
        profile=dict(line="甲线", station="甲站", recipe="甲配方", sensor_time="时刻",
                     points=dict(web_tension_n=dict(column="张力", unit="N", low=100, high=120)),
                     alarm_columns=dict(timestamp="时刻", alarm_code="编码")),
    )


def save(incident):
    return store.save_import(incident, normalize(incident)[0])


def test_rehearsal_is_idempotent_and_separate_from_plant_search_and_reuse(plant):
    field_id = save(plant)
    exercise = plant.model_copy(update={"request_id": uuid4(), "data_source": "rehearsal"})
    with ThreadPoolExecutor(max_workers=2) as pool:
        ids = list(pool.map(save, [exercise, exercise]))
    demo_id = ids[0]
    assert ids == [demo_id, demo_id]
    assert {r["case_id"]: r["rehearsal"] for r in store.cases()} == {field_id: False, demo_id: True}
    with pytest.raises(store.Conflict):
        save(exercise.model_copy(update={"data_source": "plant"}))
    assert store.imported(demo_id, raw=True)["data_source"] == "rehearsal"
    manifest = store.imported(field_id)["manifest"]
    for case_id in [field_id, demo_id, "public-sample"]:
        repair = store.Repair(expected_revision=0, status="confirmed", cause="人工复核"+case_id,
                              engineer="王工", action="复查", verification="已复测")
        store.write_repair(case_id, manifest, repair, "王工")
    assert {r["case_id"] for r in store.search_repairs(source="pilot")["items"]} == {field_id}
    assert {r["case_id"] for r in store.search_repairs(source="demo")["items"]} == {demo_id, "public-sample"}
    assert not store.repair_records(field_id, manifest, set(), pilot=True)["related"]
    demo = store.repair_records(demo_id, manifest, set(), pilot=True)
    assert demo["source"] == "demo" and [r["case_id"] for r in demo["related"]] == ["public-sample"]
    assert demo["origin"] == "rehearsal" and demo["related"][0]["origin"] == "registered"
    assert store.search_repairs(source="pilot")["items"][0]["origin"] == "plant"
    assert [r["case_id"] for r in store.repair_records("public-sample", manifest, set(), pilot=False)["related"]] == [demo_id]


def test_legacy_import_preserves_raw_digest_and_can_be_retried(plant):
    legacy = plant.model_copy(update={"data_source": None})
    data, _ = normalize(legacy)
    case_id = data["manifest"]["case_id"]
    old_raw = store.encode(legacy.model_dump(mode="json", exclude_none=True, exclude={"data_source"}))
    with store.database() as db:
        db.execute("INSERT INTO incidents VALUES (?,?,?,?,?,?,?,?,?)",
                   (case_id, "v1", legacy.title, "甲线", "甲站", old_raw, store.encode(data), store.digest(old_raw), ""))
    assert save(legacy) == case_id
    assert "data_source" not in store.imported(case_id, raw=True)
    assert not store.cases()[0]["rehearsal"]
    assert store.case_origin(case_id) == "unmarked"


def test_missing_provenance_write_rolls_back_the_incident(plant):
    with store.database() as db:
        db.execute("""CREATE TRIGGER interrupt_import BEFORE INSERT ON rehearsal_cases
                      BEGIN SELECT RAISE(ABORT, 'fixture rejection'); END""")
    with pytest.raises(sqlite3.IntegrityError):
        save(plant.model_copy(update={"data_source": "rehearsal"}))
    assert not store.cases() and not store.profiles()

def shipped_rehearsal():
    file = Path(__file__).resolve().parents[2] / "frontend" / "src" / "lib" / "coating-rehearsal.json"
    return json.loads(file.read_text(encoding="utf8"))


def rehearsal_incident(plant):
    sources = shipped_rehearsal()
    return plant.model_copy(update=dict(
        **sources, sensor_file="工厂.csv", alarm_file="现场.csv", title="正式事故",
        start="2026-01-12 08:00", end="2026-01-12 08:06",
        profile=plant.profile.model_copy(update={
            "sensor_time":"时间", "points":{"web_tension_n":plant.profile.points["web_tension_n"].model_copy(update={"column":"卷材张力"})},
            "alarm_columns":{"timestamp":"时间", "alarm_code":"报警码"},
        }),
    ))


def reorder_export(content):
    header, *rows = csv.reader(io.StringIO(content))
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(header[::-1])
    writer.writerows(row[::-1] for row in reversed(rows))
    return output.getvalue()


def test_reordered_demo_files_cannot_be_labelled_plant_and_keep_column_meaning(plant):
    item = rehearsal_incident(plant)
    item.sensor_csv = reorder_export(item.sensor_csv)
    item.alarm_csv = reorder_export(item.alarm_csv)
    assert known_rehearsal(item.sensor_csv, item.alarm_csv)
    for api in (pilot.preview, pilot.import_incident):
        with pytest.raises(MappingError, match="内置演练"):
            api(item)
    changed_binding = item.sensor_csv.replace("卷材张力,二区温度", "二区温度,卷材张力")
    assert not known_rehearsal(changed_binding, item.alarm_csv)
    rows = item.alarm_csv.splitlines()
    assert not known_rehearsal(item.sensor_csv, "\n".join([rows[0], rows[1], rows[1]]))
    assert not known_rehearsal(item.sensor_csv, item.alarm_csv + rows[1] + "\n")
    item.data_source = None
    assert pilot.import_incident(item)["case_id"] == store.cases()[0]["case_id"]
    assert store.cases()[0]["rehearsal"]


def test_previous_migration_is_rescanned_for_reordered_demo_without_rewriting_incident(plant):
    item = rehearsal_incident(plant)
    item.sensor_csv, item.alarm_csv = reorder_export(item.sensor_csv), reorder_export(item.alarm_csv)
    item.data_source = None
    manifest, _ = normalize(item)
    del manifest["manifest"]["data_source"]
    case = store.save_import(item, manifest)
    with store.database() as db:
        before = tuple(db.execute("SELECT raw,normalized,digest FROM incidents WHERE id=?", (case,)).fetchone())
        assert not db.execute("SELECT 1 FROM rehearsal_cases WHERE case_id=?", (case,)).fetchone()
        db.execute("DELETE FROM pilot_migrations")
        db.execute("INSERT INTO pilot_migrations VALUES ('builtin-coating-provenance-v1')")
    assert store.cases()[0]["rehearsal"]
    with store.database() as db:
        assert tuple(db.execute("SELECT raw,normalized,digest FROM incidents WHERE id=?", (case,)).fetchone()) == before
        assert db.execute("SELECT COUNT(*) FROM rehearsal_cases WHERE case_id=?", (case,)).fetchone()[0] == 1


def test_builtin_csv_fingerprint_accepts_standard_csv_formatting_but_rejects_plant_label(plant):
    original = rehearsal_incident(plant)
    sensors = io.StringIO(newline="")
    csv.writer(sensors, quoting=csv.QUOTE_ALL).writerows(csv.reader(io.StringIO(original.sensor_csv)))
    original.sensor_csv = "\ufeff" + sensors.getvalue()
    original.alarm_csv = original.alarm_csv.replace("\n","\r\n") + "\r\n"
    assert known_rehearsal(original.sensor_csv, original.alarm_csv)
    for api in (pilot.preview, pilot.import_incident):
        with pytest.raises(MappingError, match="内置演练"):
            api(original)
    assert not store.cases()
    original.sensor_csv = original.sensor_csv.replace("136","137")
    case = pilot.import_incident(original)["case_id"]
    assert not store.cases()[0]["rehearsal"] and store.imported(case, raw=True)["data_source"] == "plant"


def test_old_unmarked_builtin_requests_replay_and_old_database_gets_a_marker_only(plant):
    incident = rehearsal_incident(plant).model_copy(update={"data_source":None})
    case = save(incident)
    assert save(incident) == case and store.cases()[0]["rehearsal"]
    with store.database() as db:
        before = tuple(db.execute("SELECT raw,normalized,digest FROM incidents WHERE id=?", (case,)).fetchone())
        db.execute("DELETE FROM rehearsal_cases")
        db.execute("DELETE FROM pilot_migrations")
    assert store.cases()[0]["rehearsal"]
    assert store.case_origin(case) == "rehearsal"
    assert save(incident) == case
    with store.database() as db:
        assert tuple(db.execute("SELECT raw,normalized,digest FROM incidents WHERE id=?", (case,)).fetchone()) == before
    assert "data_source" not in json.loads(before[0])


def test_export_reports_independent_repair_mode_and_latest_revision(plant, monkeypatch):
    monkeypatch.setenv("FORGEPULSE_PILOT_LOCAL_WRITE", "1")
    from forgepulse_api.main import export_report
    from forgepulse_api.security import Principal

    case = "coating_line_airflow_002"
    engineer = Principal("qa", "engineer", False)
    assert pilot.diagnose(case, "off").primary_root_cause.fault_mode_id == "FM-003"
    repair = store.Repair(expected_revision=0, status="confirmed", cause="探头漂移", action="复查探头",
                          verification="复测稳定", engineer="王工", fault_mode_id="FM-001")
    pilot.save_repair(case, repair, engineer)
    report = export_report(case, engineer).body.decode()
    assert "**案例来源**：注册样例" in report
    assert "- 系统首位候选：FM-003 ·" in report and "- 工程师归档故障模式：FM-001 · 干燥二区" in report
    assert "- 实际原因：探头漂移" in report
    pilot.save_repair(case, repair.model_copy(update={"expected_revision": 1, "status": "unresolved",
                                                       "cause": "", "fault_mode_id": ""}), engineer)
    revision = export_report(case, engineer).body.decode()
    assert "维修结果 · 第 2 版" in revision and "- 工程师归档故障模式：未选择故障模式" in revision
    assert "维修结果 · 第 1 版" not in revision
    assert "**案例来源**：现场导入" in export_report(save(plant), engineer).body.decode()


def test_repair_report_is_frozen_per_revision_and_retries_do_not_rewrite_it(plant, monkeypatch):
    import hashlib
    from fastapi import HTTPException
    from forgepulse_api.security import Principal
    from forgepulse_api.services.report_writer import render_markdown_report
    case = save(plant)
    actor = Principal("qa", "engineer", False)
    repair = store.Repair(expected_revision=0, status="unresolved", cause="", action="观察原始记录",
                          verification="复核下一班采样", engineer="王工")
    original = pilot.save_repair(case, repair, actor)
    first = pilot.frozen_repair_report(case, 1, actor).body
    frozen = original["diagnosis_at_save"]
    assert frozen["primary"] is None
    assert hashlib.sha256(first).hexdigest() == frozen["report_sha256"]
    assert plant.request_id.hex in first.decode()
    changed = pilot.diagnose(case, "off")
    changed.incident_summary = "新算法重新分析后的摘要"
    monkeypatch.setattr(pilot, "diagnose", lambda *args: changed)
    assert pilot.save_repair(case, repair, actor) == original
    next_repair = repair.model_copy(update={"expected_revision":1, "verification":"另行检查传感器"})
    next_saved = pilot.save_repair(case, next_repair, actor)
    assert next_saved["diagnosis_at_save"]["report_sha256"] != frozen["report_sha256"]
    assert pilot.frozen_repair_report(case, 1, actor).body == first
    assert changed.incident_summary in pilot.frozen_repair_report(case, 2, actor).body.decode()

    legacy = next_repair.model_copy(update={"expected_revision":2, "action":"旧版写入"})
    old = store.write_repair(case, changed.mapping_profile, legacy, "qa")
    assert "历史版本未留存" in render_markdown_report(changed, repair=old)
    with pytest.raises(HTTPException) as missing:
        pilot.frozen_repair_report(case, 3, actor)
    assert missing.value.status_code == 404
    with pytest.raises(HTTPException):
        pilot.frozen_repair_report("unknown", 1, actor)
