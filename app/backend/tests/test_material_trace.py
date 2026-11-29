from datetime import datetime, timezone
from uuid import uuid4

import pytest

from forgepulse_api import pilot
from forgepulse_api.services.line_mapping import Incident, MappingError, normalize
from forgepulse_api.services.material_trace import trace_material
from forgepulse_api.services.report_writer import render_markdown_report


def trace(rows, header="卷号,批次,上卷时间,下卷时间,产线,工位"):
    return trace_material(header + "\n" + rows, "卷料班报.csv", "一线", "涂布", "+08:00",
                          datetime(2026, 1, 1, 0, 0, tzinfo=timezone.utc),
                          datetime(2026, 1, 1, 0, 10, tzinfo=timezone.utc))


def test_roll_handoff_gaps_and_overlap_across_timezones():
    result = trace("\n".join([
        "A,第2批,2026-01-01 07:58,2026-01-01 08:02,一线,涂布",
        "B,第2批,2026-01-01T00:01Z,2026-01-01 08:04,一线,涂布",
        "C,,2026-01-01 08:06,2026-01-01 08:10,一线,涂布",
        "D,,2026-01-01 08:10,2026-01-01 08:20,一线,涂布",
        "旁线,,2026-01-01 07:58,2026-01-01 08:59,二线,涂布",
        "下游,,2026-01-01 07:58,2026-01-01 08:59,一线,分切",
        "前卷,,2026-01-01 07:30,2026-01-01 08:00,一线,涂布",
    ]))
    assert (result.total_rows, result.station_rows) == (7, 5)
    assert [(m.roll_id, m.row) for m in result.matches] == [("A",2),("B",3),("C",4),("D",5)]
    assert result.matches[-1].start == result.matches[-1].end
    assert result.end_record_count == 1
    assert [(s.start[11:16],s.end[11:16]) for s in result.gaps] == [("00:04","00:06")]
    assert [(s.start[11:16],s.end[11:16]) for s in result.overlaps] == [("00:01","00:02")]


def test_no_coverage_and_ambiguous_endpoint():
    result = trace("")
    assert not result.matches and result.gaps == [result.window] and result.end_record_count == 0
    result = trace("X,2026-01-01 08:10,2026-01-02\nY,2026-01-01 08:08,2026-01-02", "roll_id,start,end")
    assert result.end_record_count == 2
    assert not result.overlaps


@pytest.mark.parametrize("header,rows,message", [
    ("卷号,批次", "", "缺少列"),
    ("卷号,roll_id,start,end", "", "同一字段"),
    ("卷号,start,end", ",2026-01-01,2026-01-02", "第 2 行缺少卷号"),
    ("卷号,start,end", "A,坏日期,2026-01-02", "第 2 行"),
    ("卷号,start,end", "A,2026-01-02,2026-01-01", "须晚于"),
    ("卷号,start,end,工位", "A,2026-01-01,2026-01-02,", "缺少产线或工位"),
])
def test_invalid_ledger_reports_remediable_error(header, rows, message):
    with pytest.raises(MappingError, match=message):
        trace(rows, header)


def test_preview_import_sources_report_and_scores_agree(tmp_path, monkeypatch):
    monkeypatch.setenv("FORGEPULSE_PILOT_DB",str(tmp_path/"pilot.db"))
    incident = Incident(request_id=uuid4(), title="温度排查",start="2026-01-01 08:00",end="2026-01-01 08:10",
        sensor_csv="t,x\n2026-01-01 08:02,120", alarm_csv="t,c\n2026-01-01 08:03,DRY-122",
        profile=dict(line="一线",station="涂布",recipe="甲",sensor_time="t",
                     points=dict(dryer_zone_2_temp_c=dict(column="x",unit="°C",low=80,high=99)),
                     alarm_columns=dict(timestamp="t", alarm_code="c")))
    baseline = pilot.diagnose(pilot.import_incident(incident)["case_id"])
    assert baseline.material_trace is None
    raw = "卷号,上卷时间,下卷时间\nR-001,2026-01-01 08:01,2026-01-01 08:10"
    with_ledger = Incident.model_validate(dict(incident.model_dump(),request_id=uuid4(),
                                               material_ledger={"csv":raw,"file":"MES.csv"}))
    _, preview = normalize(with_ledger)
    case_id = pilot.import_incident(with_ledger)["case_id"]
    diagnosis = pilot.diagnose(case_id)
    assert diagnosis.material_trace.model_dump() == preview["material_trace"]
    assert diagnosis.root_cause_candidates == baseline.root_cause_candidates
    assert pilot.source(case_id)["material_ledger"]["csv"] == raw
    report = render_markdown_report(diagnosis)
    assert "R-001 · 第 2 行" in report and "台账空档" in report and "末次采样" in report
