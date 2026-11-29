from datetime import datetime

import pytest

from forgepulse_api.services.line_mapping import Incident, MappingError, normalize
from forgepulse_api.services.signal_trace import PAGE_SIZE, signal_trace


def make_incident(alarm_count=2):
    alarm = "2026-01-12 08:00:01.000002,现场,A"
    incident = Incident(
        request_id="3b37a056-371f-4b67-8ae7-df28aae04fd3",
        title="趋势复核", start="2026-01-12 08:00:00", end="2026-01-12 08:00:02",
        sensor_file="质量读数.csv", alarm_file="设备报警.csv",
        sensor_csv=("采样,温度F,张力kN\n2026-01-12 08:00:02,50,0\n"
                    "2026-01-12 08:00:01.000002,,0.018\n2026-01-12 08:00:00,32,0.011\n"
                    "2026-01-12 07:59:59,18,0.500"),
        alarm_csv="时刻,编码,内容\n" + "\n".join([alarm] * alarm_count),
        profile=dict(line="A", recipe="R", station="卷材", sensor_time="采样",
                     points=dict(dryer_zone_2_temp_c=dict(column="温度F", unit="°F", low=1, high=9),
                                 web_tension_n=dict(column="张力kN", unit="kN", low=10, high=20)),
                     alarm_columns=dict(timestamp="时刻", alarm_code="编码", message="内容"),
                     alarm_codes={"现场": "DRY-122"}),
    )
    return incident


def incident_data(alarm_count=2):
    return normalize(make_incident(alarm_count))[0]


def test_trace_keeps_gaps_unit_conversion_source_rows_and_alarm_alignment():
    trace = signal_trace(incident_data())
    assert trace["units"] == {"dryer_zone_2_temp_c": "°C", "web_tension_n": "N"}
    assert (trace["sensor_count"], trace["alarm_count"], trace["pages"]) == (3, 2, 1)
    assert [r["kind"] for r in trace["records"]] == ["sensor", "sensor", "alarm", "alarm", "sensor"]
    first, missing, alarm, _, final = trace["records"]
    assert first["row"] == 4 and first["raw"]["dryer_zone_2_temp_c"] == "32"
    assert first["values"]["dryer_zone_2_temp_c"] == 0
    assert missing["values"]["dryer_zone_2_temp_c"] is None and missing["values"]["web_tension_n"] == 18
    assert missing["timestamp"] == alarm["timestamp"] and alarm["source_time"].endswith("01.000002")
    assert alarm["code"] == "DRY-122" and alarm["raw_code"] == "现场" and alarm["row"] == 2
    assert final["values"]["web_tension_n"] == 0


def test_bounded_pages_and_exact_evidence_jump_across_a_simultaneous_alarm_burst():
    data = incident_data(PAGE_SIZE + 10)
    first = signal_trace(data)
    assert first["pages"] == 2 and len(first["records"]) == PAGE_SIZE
    second = signal_trace(data, page=2)
    all_alarms = [r["row"] for r in first["records"] + second["records"] if r["kind"] == "alarm"]
    assert all_alarms == list(range(2, PAGE_SIZE + 12))
    stamp = datetime.fromisoformat("2026-01-12T08:00:01.000002+08:00")
    assert signal_trace(data, at=stamp)["page"] == 1
    assert signal_trace(data, at=stamp, alarm_row=PAGE_SIZE + 2) == second
    with pytest.raises(MappingError):
        signal_trace(data, page=3)
    with pytest.raises(MappingError):
        signal_trace(data, at=stamp, alarm_row=1)


def test_long_gap_keeps_its_source_row_after_alarm_burst_and_page_boundary():
    incident = make_incident()
    incident.end = "2026-01-12 08:00:20"
    incident.sensor_csv = "采样,温度F,张力kN\n" + "\n".join(
        f"2026-01-12 08:00:{s:02d},45,0.015" for s in (0, 1, 2, 18, 19, 20))
    incident.alarm_csv = "时刻,编码,内容\n" + "\n".join(
        ["2026-01-12 08:00:15,现场,A"] * (PAGE_SIZE - 3))
    data = normalize(incident)[0]
    first, second = signal_trace(data), signal_trace(data, page=2)
    assert first["sampling_period_seconds"] == second["sampling_period_seconds"] == 1
    assert not any("gap_before_seconds" in row for row in first["records"])
    assert [(row["row"], row.get("gap_before_seconds")) for row in second["records"]] == [(5,16), (6,None), (7,None)]


def test_irregular_samples_have_no_inferred_gap():
    incident = make_incident(0)
    incident.end = "2026-01-12 08:00:20"
    incident.sensor_csv = "采样,温度F,张力kN\n" + "\n".join(
        f"2026-01-12 08:00:{s:02d},45,0.015" for s in (0, 1, 20))
    trace = signal_trace(normalize(incident)[0])
    assert trace["sampling_period_seconds"] is None
    assert not any("gap_before_seconds" in row for row in trace["records"])
