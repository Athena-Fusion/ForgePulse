"""Regression coverage for the historical-incident pilot, using a private temporary store."""
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from pydantic import ValidationError

from forgepulse_api import pilot
from forgepulse_api.services import pilot_store as store
from forgepulse_api.services.handover import recognize
from forgepulse_api.services.line_mapping import Incident, MappingError, normalize
from forgepulse_api.services.report_writer import render_markdown_report


@pytest.fixture
def incident(tmp_path, monkeypatch):
    monkeypatch.setenv("FORGEPULSE_PILOT_DB", str(tmp_path / "pilot.db"))
    return Incident(
        request_id=uuid4(), title="跨班历史事故",
        start="2026-01-01 08:00", end="2026-01-01T08:02:00+08:00",
        sensor_file="班次读数.csv", alarm_file="报警导出.csv",
        sensor_csv="时间,烘箱,张力\n2026-01-01 08:02,212,0.133\n2026-01-01T00:00Z,212,0.133\n2026-01-01 07:59,200,0.130",
        alarm_csv="时刻,编码\n2026-01-01 08:02,现场温度\n2026-01-01 08:02,尚未归类",
        handover="张力波动，二区温度偏高，风机未见异常，怀疑辊面污染，清辊后恢复。",
        profile=dict(line="甲线", station="二区", recipe="甲配方", sensor_time="时间",
                     points=dict(dryer_zone_2_temp_c=dict(column="烘箱", unit="°F", low=80, high=99),
                                 web_tension_n=dict(column="张力", unit="kN", low=90, high=132)),
                     alarm_columns=dict(timestamp="时刻", alarm_code="编码"), alarm_codes={"现场温度": "DRY-122"}),
    )


def test_mapped_window_and_original_sources(incident):
    data, preview = normalize(incident)
    assert (preview["sensor_count"], preview["sensor_total"], preview["alarm_count"]) == (2, 3, 2)
    assert preview["unknown_codes"] == ["尚未归类"]
    assert preview["window"]["start"] == "2026-01-01T00:00:00+00:00"
    assert [row["dryer_zone_2_temp_c"] for row in data["sensor_rows"]] == ["100.0", "100.0"]
    assert data["sensor_rows"][0]["web_tension_n"] == "133.0"
    case_id = store.save_import(incident, data)
    assert store.save_import(incident, data) == case_id
    assert store.imported(case_id, raw=True)["sensor_csv"] == incident.sensor_csv
    diagnosis = pilot.diagnose(case_id)
    refs = [e.source_ref for e in diagnosis.evidence if e.source_ref]
    assert any("烘箱 = 212 °F" in ref for ref in refs)
    assert any(ref.startswith("CSV 行 2 · 原始报警码 现场温度") for ref in refs)
    report = render_markdown_report(diagnosis)
    assert "evidence match" in report.lower() and "甲配方" in report and "烘箱 = 212 °F" in report
    first = diagnosis.primary_root_cause
    assert first.evidence_match_score == round(100 * first.confidence, 1)
    evidence = {e.id: e for e in diagnosis.evidence}
    assert any(evidence[i].summary == "二区温度偏高" for i in first.evidence_ids)
    assert ("风机未见异常" not in [evidence[i].summary for i in first.evidence_ids])
    incident.title = "同编号的其他内容"
    with pytest.raises(store.Conflict):
        store.save_import(incident, data)


def test_previous_case_keeps_original_thresholds(incident):
    first, _ = normalize(incident)
    a = store.save_import(incident, first)
    incident.request_id = uuid4()
    incident.profile.points["dryer_zone_2_temp_c"].high = 105
    second, _ = normalize(incident)
    b = store.save_import(incident, second)
    assert len(store.profiles()) == 2
    assert any(e.field == "dryer_zone_2_temp_c" for e in pilot.diagnose(a).evidence)
    assert not any(e.field == "dryer_zone_2_temp_c" for e in pilot.diagnose(b).evidence)


@pytest.mark.parametrize("text,states", [
    ("换卷后张力波动，风机未见异常，怀疑辊面污染，清辊后恢复。", ["异常描述", "未见异常", "待核验", "恢复记录"]),
    ("风机频率下降而张力正常", ["异常描述", "未见异常"]),
    ("风机频率未下降，张力尚未恢复，未排除辊面污染", ["未见异常", "异常持续", "待核验"]),
    ("未见张力波动及风机频率下降", ["未见异常"]),
    ("张力波动？风机没异常，温度偏高未证实", ["待核验", "未见异常", "待核验"]),
    ("检查风机，张力没有波动", ["操作记录", "未见异常"]),
    ("若风机报警请记录时间，如风机报警请核对", ["待核验", "待核验"]),
    ("未收到风机报警，风机异常未复现", ["未见异常", "未见异常"]),
    ("未收到风机报警记录，风机无数据", ["待核验", "待核验"]),
    ("预防二区温度波动，注意到二区温度波动", ["操作记录", "异常描述"]),
])
def test_handover_preserves_polarity(text, states):
    assert [item.state for item in recognize(text)] == states


@pytest.mark.parametrize(("note", "support"), [
    ("若二区温度偏高请记录时间", []),
    ("请排查二区温度报警", []),
    ("未收到二区温度报警", []),
    ("检查发现二区温度偏高", ["检查发现二区温度偏高"]),
    ("张力波动后请排查二区温度报警", []),
])
def test_only_observed_temperature_supports_candidate(incident, note, support):
    incident.handover = note
    case_id = pilot.import_incident(incident)["case_id"]
    result = pilot.diagnose(case_id, reasoning="off")
    candidate = next(c for c in result.root_cause_candidates if c.fault_mode_id == "FM-001")
    notes = [e for e in result.evidence if e.source == "交班记录"]
    assert "".join(e.summary for e in notes) == note
    assert [e.summary for e in notes if e.id in candidate.evidence_ids] == support
    assert candidate.score_breakdown.operator_note_match == float(bool(support))
    if note.startswith("张力波动"):
        tension = next(c for c in result.root_cause_candidates if c.fault_mode_id == "FM-002")
        assert notes[0].id in tension.evidence_ids


def test_notes_alone_do_not_create_candidates(incident):
    incident.alarm_csv = "时刻,编码"
    incident.sensor_csv = "时间,烘箱,张力\n2026-01-01 08:00,194,0.11"
    data, _ = normalize(incident)
    diagnosis = pilot.diagnose(store.save_import(incident, data))
    assert diagnosis.diagnosis_status == "insufficient_evidence"
    assert not diagnosis.root_cause_candidates
    assert any(ev.source == "交班记录" for ev in diagnosis.evidence)


@pytest.mark.parametrize("attached, count", [(False, None), (True, 0)])
def test_unavailable_alarm_is_distinct_from_empty_alarm_export(incident, attached, count, monkeypatch):
    monkeypatch.setenv("FORGEPULSE_PILOT_LOCAL_WRITE", "1")
    from forgepulse_api.main import validate_case
    from forgepulse_api.services.line_mapping import Sources

    raw = incident.model_dump(exclude_none=True)
    if attached:
        raw["alarm_csv"] = "时刻,编码"
    else:
        del raw["alarm_csv"], raw["alarm_file"]
        raw["profile"]["alarm_columns"] = {}
        raw["profile"]["alarm_codes"] = {}
    item = Incident.model_validate(raw)
    files = Sources(**item.model_dump(include=set(Sources.model_fields)))
    assert pilot.inspect(files)["alarms"] == (["时刻", "编码"] if attached else [])
    data, preview = normalize(item)
    assert preview["alarm_count"] == preview["alarm_total"] == count
    case = store.save_import(item, data)
    raw_snapshot = store.imported(case, raw=True)
    assert ("alarm_file" in raw_snapshot) is attached
    result = pilot.diagnose(case)
    assert result.data_quality.alarm_source_available is attached
    assert result.data_quality.alarm_events == count
    assert validate_case(case)["alarm_rows"] == count
    assert pilot.signals(case)["alarm_count"] == count
    report = render_markdown_report(result)
    if attached:
        assert "Alarm events: 0" in report
    else:
        assert "报警原件未提供" in report and "Alarm events: 0" not in report
        assert any(item.state == "validate" and "报警原件未提供" in item.reason for item in result.agent_decisions)


def test_attached_alarms_require_mapping_and_nonempty_csv(incident):
    raw = incident.model_dump()
    raw["profile"]["alarm_columns"] = {}
    with pytest.raises(MappingError, match="映射报警"):
        normalize(Incident.model_validate(raw))
    raw["alarm_csv"] = None
    with pytest.raises(ValidationError, match="文件名"):
        Incident.model_validate(raw)


@pytest.mark.parametrize("csv,message", [
    ("时间,烘箱,烘箱\n", "重复列"),
    ("时间,张力\n", "缺列"),
    ("时间,烘箱,张力\n2026-01-01 08:00,nan,0.133", "有限数值"),
    ("时间,烘箱,张力\n2026-01-01 08:00,212,0.133\n2026-01-01T00:00Z,212,0.133", "时间戳重复"),
    ("时间,烘箱,张力\n2026-01-02 08:00,212,0.133", "时间窗内没有"),
])
def test_invalid_input_leaves_no_case(incident, csv, message):
    incident.sensor_csv = csv
    with pytest.raises(MappingError, match=message):
        pilot.import_incident(incident)
    assert not store.cases() and not store.profiles()


def test_missing_critical_signal_is_reported(incident):
    incident.profile.points["web_tension_n"].critical = True
    incident.sensor_csv = "时间,烘箱,张力\n2026-01-01 08:00,212,"
    data, preview = normalize(incident)
    assert preview["missing_fields"] == ["web_tension_n"]
    diagnosis = pilot.diagnose(store.save_import(incident, data))
    assert diagnosis.diagnosis_status == "insufficient_evidence"
    assert all(c.evidence_match_score <= 49 for c in diagnosis.root_cause_candidates)


def test_repair_retries_history_and_reuse(incident):
    case_id = pilot.import_incident(incident)["case_id"]
    before = pilot.diagnose(case_id)
    manifest = pilot.manifest_for(case_id)
    confirmed = store.Repair(expected_revision=0, status="confirmed", engineer="工程师王", cause="插头松动",
                             action="重新固定插头", verification="连续三班读数稳定")
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert {x["revision"] for x in pool.map(lambda _: store.write_repair(case_id, manifest, confirmed, "actor"), range(2))} == {1}
    with pytest.raises(store.Conflict):
        store.write_repair(case_id, manifest, confirmed.model_copy(update={"cause": "另一原因"}), "other")
    assert store.latest_repair(case_id)["cause"] == "插头松动"
    incident.request_id = uuid4()
    other = pilot.import_incident(incident)["case_id"]
    related = pilot.repairs(other)["related"]
    assert len(related) == 1 and related[0]["case_id"] == case_id and related[0]["reasons"] == ["同产线、同工位"]
    # An example repair must never appear in a plant incident.
    assert not store.repair_records("sample", manifest, set(), pilot=False)["related"]
    changed = confirmed.model_copy(update={"expected_revision": 1, "status": "unresolved", "cause": ""})
    store.write_repair(case_id, manifest, changed, "other")
    assert [item["revision"] for item in pilot.repairs(case_id)["history"]] == [2, 1]
    assert not pilot.repairs(other)["related"]
    assert before.root_cause_candidates == pilot.diagnose(case_id).root_cause_candidates
    with pytest.raises(ValidationError):
        store.Repair.model_validate(dict(confirmed.model_dump(), cause=" "))


def test_recovered_alarm_keeps_original_row_without_supporting_an_onset(incident):
    incident.alarm_csv = "时刻,编码,工况\n2026-01-01 08:02,现场温度,已解除"
    incident.profile.alarm_columns["status"] = "工况"
    incident.sensor_csv = "时间,烘箱,张力\n2026-01-01 08:00,194,0.11"
    diagnosis = pilot.diagnose(pilot.import_incident(incident)["case_id"])
    assert any(e.source_ref and "原始状态 已解除" in e.source_ref for e in diagnosis.evidence)
    assert not diagnosis.root_cause_candidates


def test_site_point_name_in_shift_note(incident):
    point = incident.profile.points["dryer_zone_2_temp_c"]
    point.column = "TT[02]"
    incident.sensor_csv = incident.sensor_csv.replace("烘箱", point.column)
    incident.handover = "tt[02]偏高，风机已恢复。"
    diagnosis = pilot.diagnose(pilot.import_incident(incident)["case_id"])
    candidate = diagnosis.primary_root_cause
    assert candidate.score_breakdown.operator_note_match == 1
    assert any(ev.id in candidate.evidence_ids and ev.summary == "tt[02]偏高" for ev in diagnosis.evidence)


def test_unrelated_dryer_zone_does_not_support_zone_two(incident):
    incident.handover = "一区温度偏高"
    diagnosis = pilot.diagnose(pilot.import_incident(incident)["case_id"])
    assert diagnosis.primary_root_cause.score_breakdown.operator_note_match == 0
    assert any(e.summary == incident.handover for e in diagnosis.evidence)


@pytest.mark.parametrize("readings,alarm,status,sensor_score", [
    (["4", "", "5"], "DRV-410", "conflicting_evidence", 0),
    (["16", "", "16"], "DRV-410", "provisional", 1),
    (["4", "", "15"], "DRV-410", "provisional", 1),
    (["10", "12", "14"], "DRV-410", "insufficient_evidence", 0),
    (["", "", ""], "DRV-410", "insufficient_evidence", 0),
    (["4", "5", "6"], "", "insufficient_evidence", None),
])
def test_drive_overload_requires_current_above_recipe_upper_limit(incident, readings, alarm, status, sensor_score):
    profile = incident.profile.model_dump()
    profile["points"] = {"drive_current_a": {"column": "电流", "unit": "A", "low": 10, "high": 14}}
    sensor_rows = [f"2026-01-01 08:0{minute},{value}" for minute, value in enumerate(readings)]
    item = Incident.model_validate({
        **incident.model_dump(), "profile": profile, "handover": "",
        "sensor_csv": "时间,电流\n" + "\n".join(sensor_rows),
        "alarm_csv": "时刻,编码\n" + (f"2026-01-01 08:01,{alarm}" if alarm else ""),
    })
    diagnosis = pilot.diagnose(pilot.import_incident(item)["case_id"])
    assert diagnosis.diagnosis_status == status
    candidate = diagnosis.primary_root_cause
    if sensor_score is None:
        assert candidate is None
        return
    assert candidate.fault_mode_id == "FM-004"
    assert candidate.score_breakdown.sensor_correlation == sensor_score
    assert candidate.evidence_match_score == (55 if sensor_score else 30)
    current = [e for e in diagnosis.evidence if e.field == "drive_current_a"]
    for observation in current:
        assert observation.source_ref.startswith("CSV 行 ")
        assert (observation.id in candidate.evidence_ids) == (float(observation.value) > 14)
    if status == "conflicting_evidence":
        alarm_id = next(e.id for e in diagnosis.evidence if e.value == alarm)
        assert any(alarm_id in msg and current[0].id in msg for msg in diagnosis.conflicting_evidence)
        assert any("高于上限" in msg for msg in diagnosis.missing_evidence)


def test_alarm_evidence_separates_simultaneous_onset_and_clearance(incident):
    incident.alarm_csv = ('时刻,编码,工况,描述\n\n2026-01-01 08:02,现场温度,已解除,"恢复\n确认"\n'
                          '2026-01-01 08:02,现场温度,发生,再次报警')
    incident.profile.alarm_columns.update(status="工况", message="描述")
    result = pilot.diagnose(pilot.import_incident(incident)["case_id"])
    cleared, active = [item for item in result.evidence if item.alarm_status is not None]
    assert cleared.alarm_status == "recovered" and cleared.source_ref.startswith("CSV 行 3 ")
    assert active.alarm_status == "发生" and active.source_ref.startswith("CSV 行 5 ")
    assert active.id in result.primary_root_cause.evidence_ids
    assert not any(cleared.id in c.evidence_ids for c in result.root_cause_candidates)
    event = next(ev for ev in result.timeline if cleared.id in ev.evidence_ids)
    assert event.severity == "info" and "已解除" in event.title
    assert "已解除" in render_markdown_report(result)


def test_bad_alarm_time_names_physical_source_row(incident):
    incident.alarm_csv = '时刻,编码\n\n错误时刻,"现场\n温度"'
    with pytest.raises(ValueError, match="报警第 3 行"):
        normalize(incident)


def test_data_quality_counts_each_mapped_reading_in_the_window(incident):
    incident.end = "2026-01-01 08:03"
    incident.sensor_csv = ("时间,烘箱,张力\n2026-01-01 07:59,212,0.13\n"
                           "2026-01-01 08:01,212,\n2026-01-01 08:02,,0.13\n2026-01-01 08:03,,0")
    result = pilot.diagnose(pilot.import_incident(incident)["case_id"])
    assert result.data_quality.sensor_value_counts == {"dryer_zone_2_temp_c": 1, "web_tension_n": 2}
    assert result.data_quality.sensor_rows == 3
    assert "有效读数：3/6" in render_markdown_report(result)
    assert result.primary_root_cause.fault_mode_id == "FM-001"
    assert result.diagnosis_status != "confirmed"
    assert any("仅有一个有效读数" in detail for detail in result.missing_evidence)


@pytest.mark.parametrize(("note", "supports"), [
    ("No temperature alarm occurred.", False),
    ("If the dryer temperature rises, notify maintenance.", False),
    ("Please check dryer temperature.", False),
    ("Temperature remained normal.", False),
    ("Dryer temperature recorded.", False),
    ("Dryer temperature was below the normal range.", True),
    ("Dryer temperature is not yet stable.", True),
    ("Dryer temperature rose above the limit.", True),
    ("Fan frequency remained stable, but dryer temperature rose.", True),
])
def test_english_handover_requires_an_observation(incident, note, supports):
    incident.handover = note
    result = pilot.diagnose(pilot.import_incident(incident)["case_id"])
    candidate = next(c for c in result.root_cause_candidates if c.fault_mode_id == "FM-001")
    raw = next(e for e in result.evidence if e.source == "交班记录")
    assert raw.summary == note
    assert (raw.id in candidate.evidence_ids) == supports
    assert (candidate.score_breakdown.operator_note_match > 0) == supports


@pytest.mark.parametrize(("note", "target_modes"), [
    ("调整风机后张力波动", {"FM-002"}),
    ("张力恢复后风机频率下降", {"FM-003"}),
    ("风机频率低于正常范围", {"FM-003"}),
    ("若风机报警，记录张力波动的时刻", set()),
    ("风机正常。Dryer temperature fell below the limit.", {"FM-001"}),
    ("张力偏高，fan frequency dropped.", {"FM-002", "FM-003"}),
    ("Dryer zone one temperature drifted.", set()),
    ("三区温度升高", set()),
    ("第十二区温度偏高", set()),
    ("一区和二区温度均偏高", {"FM-001"}),
    ("Dryer zone 1 temperature drifted at 2 pm.", set()),
    ("Dryer zone 12 temperature rose.", set()),
    ("Temperature rose in dryer zones 1 and 2.", {"FM-001"}),
    ("Fan frequency dropped, but web tension was stable.", {"FM-003"}),
])
def test_handover_names_the_equipment_with_the_finding(note, target_modes):
    from forgepulse_api.services.case_loader import load_case_data
    from forgepulse_api.services.diagnosis import DiagnosisAgent
    case = "coating_line_airflow_002"
    data = load_case_data(case)
    data["manifest"]["operator_note"] = note
    data["alarm_rows"].append(dict(data["alarm_rows"][0], alarm_code="TEN-204", status="active"))
    diagnosis = DiagnosisAgent(case, data, reasoning="off").run()
    candidates = [*diagnosis.root_cause_candidates, *diagnosis.downstream_effects]
    assert {c.fault_mode_id for c in candidates if c.score_breakdown.operator_note_match} == target_modes
    notes = {e.id for e in diagnosis.evidence if e.source == "交班记录"}
    for c in candidates:
        assert bool(notes.intersection(c.evidence_ids)) == (c.fault_mode_id in target_modes)
