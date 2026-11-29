from uuid import uuid4

import pytest

from forgepulse_api import pilot
from forgepulse_api.services import pilot_store
from forgepulse_api.services.handover import recognize
from forgepulse_api.services.line_mapping import Incident, normalize


@pytest.mark.parametrize(
    ("text", "state"),
    [
        ("巡检看见无规律白点", "异常描述"),
        ("换卷时极耳出现打皱", "异常描述"),
        ("巡检时极片表面出现烘裂", "异常描述"),
        ("正极极片有划痕", "异常描述"),
        ("极片出现裂纹", "异常描述"),
        ("未见白点", "未见异常"),
        ("无明显划痕", "未见异常"),
        ("是否出现白点？", "待核验"),
        ("疑似裂纹", "待核验"),
        ("班后检查极片划痕", "操作记录"),
        ("预防极耳出现打皱", "操作记录"),
        ("若发现划痕请记录卷号", "待核验"),
        ("极片白点数量为0个", "未见异常"),
        ("白点已消失", "恢复记录"),
        ("调整风量后白点未消失", "异常持续"),
    ],
)
def test_surface_findings_distinguish_observation_from_absence_or_instruction(text, state):
    observation, = recognize(text)
    assert observation.state == state
    assert observation.modes == ()


def test_equipment_mentioned_near_a_surface_defect_needs_its_own_abnormal_reading():
    related, measured, negative = recognize("调整张力后仍有白点；张力偏高伴随极耳打皱；张力正常")
    assert (related.state, related.modes) == ("异常描述", ())
    assert (measured.state, measured.modes) == ("异常描述", ("FM-002",))
    assert (negative.state, negative.modes) == ("未见异常", ("FM-002",))


@pytest.mark.parametrize(("text", "state", "modes"), [
    ("接纸时发生断纸", "异常描述", ()),
    ("纸幅横向跑偏", "异常描述", ()),
    ("张力辊后断带", "异常描述", ()),
    ("横向张力分布偏斜", "异常描述", ()),
    ("放卷张力波动伴随纸幅跑偏", "异常描述", ("FM-002",)),
    ("若发现纸幅跑偏请记录", "待核验", ()),
    ("未见横向张力分布偏斜", "未见异常", ()),
    ("预防断带", "操作记录", ()),
    ("极片横向面密度不均", "异常描述", ()),
    ("厚度仪报告面密度偏低", "异常描述", ()),
    ("面密度和厚度均偏低", "异常描述", ("FM-005",)),
    ("厚度和面密度均偏低", "异常描述", ("FM-005",)),
])
def test_transverse_observations_keep_the_correct_signal(text, state, modes):
    observation, = recognize(text)
    assert (observation.state, observation.modes) == (state, modes)


@pytest.mark.parametrize(("note", "matched"), [
    ("电机测值偏低", False),
    ("低驱动电流报警", False),
    ("驱动电流偏低且辊面有污染", True),
    ("驱动电流先偏低后又超过上限", True),
    ("驱动电流偏高", True),
])
def test_imported_note_only_supports_drive_resistance_when_direction_agrees(tmp_path, monkeypatch, note, matched):
    monkeypatch.setenv("FORGEPULSE_PILOT_DB", str(tmp_path / "pilot.db"))
    when = "2026-03-02 08:00"
    item = Incident(
        request_id=uuid4(), title="驱动报警", start=when, end="2026-03-02 08:05",
        sensor_csv=f"时间,电机测值\n{when},2", alarm_csv=f"时间,编码\n{when},DRV-410", handover=note,
        profile={"line":"甲线", "station":"驱动", "recipe":"A", "sensor_time":"时间",
                 "points":{"drive_current_a":{"column":"电机测值", "unit":"A", "low":5, "high":10}},
                 "alarm_columns":{"timestamp":"时间", "alarm_code":"编码"}},
    )
    data, _ = normalize(item)
    diagnosis = pilot.diagnose(pilot_store.save_import(item, data), reasoning="off")
    candidate = next(c for c in diagnosis.root_cause_candidates if c.fault_mode_id == "FM-004")
    notes = {e.id for e in diagnosis.evidence if e.source == "交班记录"}
    assert notes
    assert candidate.score_breakdown.operator_note_match == float(matched)
    assert bool(notes.intersection(candidate.evidence_ids)) == matched
