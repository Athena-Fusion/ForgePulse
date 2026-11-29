"""Historical reference comparisons remain descriptive and preserve source records."""
from uuid import uuid4

import pytest
from pydantic import ValidationError

from forgepulse_api import pilot
from forgepulse_api.services.line_mapping import Incident, MappingError, normalize
from forgepulse_api.services.report_writer import render_markdown_report


@pytest.fixture
def case():
    return {
        "request_id": uuid4(), "title": "二区异常", "start": "2026-01-02 08:00", "end": "2026-01-02 08:05",
        "sensor_csv": "时间,温度,张力,风频\n2026-01-02 08:00,194,0.11,\n2026-01-02 08:03,212,,\n2026-01-02 08:04,195.8,0.125,",
        "alarm_csv": "时间,码\n2026-01-02 08:02,DRY-122",
        "profile": {"line":"涂布线","station":"二区","recipe":"甲","sensor_time":"时间","utc_offset":"+08:00",
                    "points": {"dryer_zone_2_temp_c":{"column":"温度","unit":"°F","low":80,"high":99},
                               "web_tension_n":{"column":"张力","unit":"kN","low":100,"high":125},
                               "fan_frequency_hz":{"column":"风频","unit":"Hz","low":45,"high":53}},
                    "alarm_columns":{"timestamp":"时间","alarm_code":"码"}},
        "reference_run": {
            "file":"历史班记录.csv","source":"导出单 H-307", "reviewer":"质量工程师", "kind":"normal_changeover",
            "line":"涂布线","station":"二区","recipe":"甲","confirmed":True,
            "csv":"时间,温度,张力,产线,配方\n2026-01-02 07:02,195.8,,涂布线,甲\n2026-01-01T23:00:00Z,192.2,0.111,涂布线,甲\n2026-01-02 07:01,194,0.125,涂布线,甲"
        }
    }


def test_case_import_preview_and_report_agree_without_changing_diagnosis(case, tmp_path, monkeypatch):
    monkeypatch.setenv("FORGEPULSE_PILOT_DB", str(tmp_path/"pilot.sqlite"))
    bare = Incident.model_validate({**case, "reference_run":None})
    before = pilot.diagnose(pilot.import_incident(bare)["case_id"])
    assert before.reference_comparison is None
    assert "同配方历史参考段" not in render_markdown_report(before)
    submitted = Incident.model_validate({**case, "request_id": uuid4()})
    preview = pilot.preview(submitted)["reference_comparison"]
    case_id = pilot.import_incident(submitted)["case_id"]
    after = pilot.diagnose(case_id)
    assert after.root_cause_candidates == before.root_cause_candidates
    assert after.evidence == before.evidence and after.diagnosis_status == before.diagnosis_status
    assert pilot.source(case_id)["reference_run"]["csv"] == case["reference_run"]["csv"]
    assert preview == after.reference_comparison.model_dump()
    assert preview["first"] == "2026-01-01T23:00:00+00:00" and preview["largest_sample_gap_seconds"] == 60
    temp, tension, fan = preview["points"]
    assert temp["unit"] == "°C" and temp["reference"] == dict(low=89, median=90, high=91, valid=3, missing=0)
    assert temp["incident"]["median"] == 91 and temp["outside"] == 1
    assert tension["reference"]["median"] == 118 and tension["reference"]["missing"] == 1
    assert tension["incident"]["valid"] == 2 and tension["outside"] is None
    assert not fan["reference_column_present"] and fan["reference"]["missing"] == 3 and fan["outside"] is None
    report = render_markdown_report(after)
    assert all(word in report for word in ["同配方历史参考段","导出单 H-307","质量工程师","1/3","未提供参考列"])


@pytest.mark.parametrize("field,value,error", [
    ("recipe","乙","配方"), ("station","一区","工位"), ("line","乙线","产线"),
    ("csv","时间,温度,配方\n2026-01-01 07:02,195.8,乙","审核归属不符"),
    ("csv","时间,温度\n2026-01-02T00:00:00Z,194","早于事故开始"),
    ("csv","时间,温度\n2026-01-02 07:00,194\n2026-01-01T23:00Z,195.8","时间戳重复"),
    ("csv","时间,温度\n2026-01-02 07:00,194\n2026-01-02 07:01,\n2026-01-02 07:02,195.8","有效读数"),
    ("csv","时间,温度\n2026-01-01 07:02,inf","有限数值"),
    ("csv","日期,温度\n2026-01-01,22","采样时间列"),
    ("csv","时间,温度\n时间不详,22","第 2 行"),
])
def test_unusable_reference_is_rejected(case, field, value, error):
    case["reference_run"][field] = value
    with pytest.raises(MappingError, match=error):
        normalize(Incident.model_validate(case))


@pytest.mark.parametrize("field,value",[("reviewer"," "),("source"," "),("kind","unknown"),("confirmed",False)])
def test_reference_requires_positive_review_and_provenance(case, field, value):
    case["reference_run"][field] = value
    with pytest.raises(ValidationError):
        Incident.model_validate(case)


def test_missing_accident_readings_never_enter_the_comparison_denominator(case):
    case["reference_run"]["csv"] += "\n2026-01-02 07:04,194,0.123,涂布线,甲"
    _, preview = normalize(Incident.model_validate(case))
    tension = preview["reference_comparison"]["points"][1]
    assert tension["reference"]["valid"] == 3 and tension["reference"]["missing"] == 1
    assert tension["outside"] == 1 and tension["incident"]["valid"] == 2
    assert tension["incident"]["missing"] == 1
