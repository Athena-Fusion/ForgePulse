from uuid import uuid4

import pytest
from pydantic import ValidationError

from forgepulse_api import pilot
from forgepulse_api.services import pilot_store
from forgepulse_api.services.line_mapping import Incident, normalize
from forgepulse_api.services.report_writer import render_markdown_report
from forgepulse_api.services.signal_trace import signal_trace


def export(**kwargs):
    fields = dict(
        request_id=uuid4(), title="换卷时的温度与张力", data_source="plant",
        start="2026-04-03 08:00", end="2026-04-03 08:03",
        sensor_csv=("时间,烘温,张力\n2026-04-03 08:00,80,110\n2026-04-03 08:01,83,115\n"
                    "2026-04-03 08:02,88,120\n2026-04-03 08:03,95,125"),
        alarm_csv="时间,报警码",
        profile=dict(line="甲线", station="烘干", recipe="A", sensor_time="时间",
                     points=dict(dryer_zone_2_temp_c=dict(column="烘温", unit="°C"),
                                 web_tension_n=dict(column="张力", unit="N", low=None, high=None)),
                     alarm_columns=dict(timestamp="时间", alarm_code="报警码")),
    )
    fields.update(kwargs)
    return Incident(**fields)


@pytest.mark.parametrize(("note", "expected_score"), [("横向面密度不均", 0.30), ("厚度偏低", 0.40)])
def test_coat_weight_and_edge_trace_are_independent_of_thickness(tmp_path, monkeypatch, note, expected_score):
    monkeypatch.setenv("FORGEPULSE_PILOT_DB", str(tmp_path / "pilot.db"))
    item = export(
        sensor_csv="时间,涂层面密度,纸边\n2026-04-03 08:00,12.5,34000",
        alarm_csv="时间,报警码\n2026-04-03 08:00,QCS-318", handover=note,
        profile=dict(line="甲", station="涂布", recipe="A", sensor_time="时间",
                     points=dict(coat_weight_g_m2=dict(column="涂层面密度", unit="mg/cm²"),
                                 web_edge_position_mm=dict(column="纸边", unit="µm")),
                     alarm_columns=dict(timestamp="时间", alarm_code="报警码")),
    )
    data, preview = normalize(item)
    case_id = pilot_store.save_import(item, data)
    trace = signal_trace(pilot_store.imported(case_id))
    assert set(preview["unbounded_fields"]) == {"coat_weight_g_m2", "web_edge_position_mm"}
    assert trace["units"] == {"coat_weight_g_m2": "g/m²", "web_edge_position_mm": "mm"}
    assert trace["records"][0]["values"] == {"coat_weight_g_m2": 125, "web_edge_position_mm": 34}
    assert trace["records"][0]["raw"] == {"coat_weight_g_m2": "12.5", "web_edge_position_mm": "34000"}
    result = pilot.diagnose(case_id)
    effect, = result.downstream_effects
    assert effect.fault_mode_id == "FM-005"
    assert effect.score_breakdown.total == expected_score
    note_ids = {e.id for e in result.evidence if e.source == "交班记录"}
    assert bool(note_ids.intersection(effect.evidence_ids)) == (expected_score == 0.40)


@pytest.mark.parametrize(("note", "edge_mm", "expected"), [
    ("极片横向面密度不均，纸幅横向跑偏", 34, {"核对同卷横向面密度", "核对各工位的卷材边缘轨迹"}),
    ("风机皮带跑偏，卷材边缘正常", 34, set()),
    ("面密度正常，是否发生断纸？", 34, set()),
    ("", 38, {"核对各工位的卷材边缘轨迹"}),
])
def test_measurement_check_requires_an_observation_or_limit_violation(tmp_path, monkeypatch, note, edge_mm, expected):
    monkeypatch.setenv("FORGEPULSE_PILOT_DB", str(tmp_path / "pilot.db"))
    item = export(
        handover=note, sensor_csv=f"时间,纸边\n2026-04-03 08:00,{edge_mm}", alarm_csv=None,
        profile=dict(line="甲", station="涂布", recipe="A", sensor_time="时间",
                     points=dict(web_edge_position_mm=dict(column="纸边", unit="mm", low=30, high=36))),
    )
    result = pilot.diagnose(pilot.import_incident(item)["case_id"])
    assert result.diagnosis_status == "insufficient_evidence"
    assert result.primary_root_cause is None
    checks = [action for action in result.recommended_actions if action.detail.startswith("依据 EV-")]
    assert {action.title for action in checks} == expected
    for action in checks:
        assert action.type == "collect_data" and not action.linked_candidate_ids
        assert any(e.id in action.detail for e in result.evidence)
        assert action.detail in result.work_order_draft.tasks
        assert action.detail in render_markdown_report(result)


def test_no_bounds_preserves_observations_without_root_cause_points(tmp_path, monkeypatch):
    monkeypatch.setenv("FORGEPULSE_PILOT_DB", str(tmp_path / "pilot.db"))
    item = export(
        reference_run=dict(file="历史.csv", csv=("时间,烘温,张力\n2026-04-02 08:00,75,100\n"
                                           "2026-04-02 08:01,76,101\n2026-04-02 08:02,77,102"),
                           source="历史归档", reviewer="赵工", kind="steady", line="甲线", station="烘干",
                           recipe="A", confirmed=True))
    data, preview = normalize(item)
    assert preview["unbounded_fields"] == ["dryer_zone_2_temp_c", "web_tension_n"]
    assert preview["missing_fields"] == []
    assert data["manifest"]["thresholds"] == dict(dryer_zone_2_temp_c=None, web_tension_n=None)
    case = pilot.import_incident(item)["case_id"]
    assert pilot.import_incident(item)["case_id"] == case
    result = pilot.diagnose(case)
    assert result.diagnosis_status == "insufficient_evidence"
    assert result.primary_root_cause is None and not result.root_cause_candidates and not result.downstream_effects
    assert all(point.outside == 4 for point in result.reference_comparison.points)
    assert len(result.timeline) == 2 and all(e.severity == "info" for e in result.timeline)
    assert all("实测趋势" in event.title for event in result.timeline)
    assert all(e.source_ref and "CSV 行 5" in e.source_ref for e in result.evidence if e.field)
    assert not any(link.relation == "supported_by" for link in result.evidence_links)
    assert any("配方上下限" in reason for reason in result.missing_evidence)
    assert "仅观测，配方上下限未提供" in render_markdown_report(result)
    trace = signal_trace(pilot_store.imported(case))
    assert trace["sensor_count"] == 4 and trace["records"][-1]["raw"]["dryer_zone_2_temp_c"] == "95"


def test_alarm_and_note_do_not_promote_an_unbounded_trend(tmp_path, monkeypatch):
    monkeypatch.setenv("FORGEPULSE_PILOT_DB", str(tmp_path / "pilot.db"))
    item = export(alarm_csv="时间,报警码\n2026-04-03 08:01,DRY-122", handover="烘温偏高")
    result = pilot.diagnose(pilot.import_incident(item)["case_id"])
    candidate = result.primary_root_cause
    assert result.diagnosis_status == "insufficient_evidence"
    assert candidate.fault_mode_id == "FM-001" and candidate.score_breakdown.alarm_match == 1
    assert candidate.score_breakdown.sensor_correlation == 0
    assert not set(candidate.evidence_ids).intersection(e.id for e in result.evidence if e.field)

    # Confirmed limits on one field still work independently of the unbounded point.
    item.request_id = uuid4()
    point = item.profile.points["dryer_zone_2_temp_c"]
    point.low, point.high = 70, 90
    confirmed = pilot.diagnose(pilot.import_incident(item)["case_id"])
    assert confirmed.primary_root_cause.score_breakdown.sensor_correlation == 1
    assert confirmed.diagnosis_status == "provisional"
    assert all(e.field != "web_tension_n" for e in confirmed.evidence if e.id in confirmed.primary_root_cause.evidence_ids)


@pytest.mark.parametrize("update", [{"low": 0}, {"high": 10}, {"low": 1, "high": 0}])
def test_partial_or_reversed_limits_rejected(update):
    profile = export().profile.model_dump(exclude_none=True)
    profile["points"]["dryer_zone_2_temp_c"].update(update)
    with pytest.raises(ValidationError, match="上下限|下限须小于上限"):
        export(profile=profile)


def test_saved_mapping_identifies_rehearsal_only_then_shared_use(tmp_path, monkeypatch):
    monkeypatch.setenv("FORGEPULSE_PILOT_DB", str(tmp_path / "pilot.db"))
    pilot.import_incident(export(data_source="rehearsal"))
    assert pilot_store.profiles()[0]["rehearsal_only"] is True
    pilot.import_incident(export())
    (shared,) = pilot_store.profiles()
    assert shared["rehearsal_only"] is False


@pytest.mark.parametrize("with_alarm", [False, True])
def test_in_band_ramp_is_visible_but_does_not_confirm_an_equipment_fault(tmp_path, monkeypatch, with_alarm):
    monkeypatch.setenv("FORGEPULSE_PILOT_DB", str(tmp_path / "private.db"))
    item = export(alarm_csv="时间,报警码" + ("\n2026-04-03 08:01,DRY-122" if with_alarm else ""))
    for point, band in zip(item.profile.points.values(), ((80, 95), (110, 125)), strict=True):
        point.low, point.high = band
    diagnosis = pilot.diagnose(pilot.import_incident(item)["case_id"], "off")
    observed = [ev for ev in diagnosis.evidence if ev.field]
    assert {e.field for e in observed} == {"dryer_zone_2_temp_c", "web_tension_n"}
    assert all(e.limit_assessment == "within_limits" and "CSV 行" in e.source_ref for e in observed)
    ids = {e.id for e in observed}
    assert all(t.severity == "info" for t in diagnosis.timeline if ids.intersection(t.evidence_ids))
    assert all(not ids.intersection(c.evidence_ids) for c in diagnosis.root_cause_candidates)
    assert "全段在配方限值内" in render_markdown_report(diagnosis)
    if with_alarm:
        assert diagnosis.primary_root_cause.score_breakdown.alarm_match == 1
        assert diagnosis.primary_root_cause.score_breakdown.sensor_correlation == 0
    else:
        assert diagnosis.primary_root_cause is None and diagnosis.root_cause_candidates == []
