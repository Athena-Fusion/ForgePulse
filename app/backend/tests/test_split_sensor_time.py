"""Split calendar/clock exports must preserve the two original cells through import."""
from datetime import datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError

from forgepulse_api import pilot
from forgepulse_api.services import pilot_store
from forgepulse_api.services.line_mapping import Incident, normalize
from forgepulse_api.services.plant_csv import MappingError, local_split_timestamp
from forgepulse_api.services.report_writer import render_markdown_report


@pytest.fixture
def payload(tmp_path, monkeypatch):
    monkeypatch.setenv("FORGEPULSE_PILOT_DB", str(tmp_path / "private.sqlite"))
    return {
        "request_id": uuid4(), "title": "分列时刻专项", "start": "2020-07-29T12:00", "end": "2020-07-29T12:01",
        "sensor_csv": "Date,Time,amps\n07/29/2020,0.5,16\n07/29/2020,12:00:01.250,13",
        "alarm_csv": "time,code\n2020-07-29T12:00,DRV-410",
        "profile": {
            "line": "测试线", "station": "驱动", "recipe": "A", "utc_offset": "+08:00",
            "sensor_date": "Date", "sensor_time": "Time", "sensor_date_order": "MDY",
            "points": {"drive_current_a": {"column": "amps", "unit": "A", "low": 10, "high": 14}},
            "alarm_columns": {"timestamp": "time", "alarm_code": "code"},
        },
    }


def test_split_import_and_reference_keep_original_cells_and_agree_with_window(payload):
    payload["reference_run"] = {
        "file": "reference.csv", "source": "过往参考", "reviewer": "复核人", "kind": "steady",
        "line": "测试线", "station": "驱动", "recipe": "A", "confirmed": True,
        "csv": "Date,Time,amps\n07/28/2020,0.5,10\n07/28/2020,12:01,11\n07/28/2020,12:02:00,12",
    }
    selected = pilot.sample_window(pilot.SampleWindow(sensor_date_order="MDY",
        first={"date": "07/29/2020", "time": "12:00:01.250"}, last={"date": "07/29/2020", "time": "0.5"}))
    assert selected == {"start": "2020-07-29T12:00:00", "end": "2020-07-29T12:00:01.250000"}
    item = Incident.model_validate({**payload, **selected})
    cid = pilot.import_incident(item)["case_id"]
    assert pilot.import_incident(item)["case_id"] == cid
    case = pilot_store.imported(cid)
    assert [r["timestamp"] for r in case["sensor_rows"]] == [
        "2020-07-29T04:00:00+00:00", "2020-07-29T04:00:01.250000+00:00"]
    ref = case["manifest"]["reference_comparison"]
    assert (ref["first"], ref["last"], ref["rows"]) == ("2020-07-28T04:00:00+00:00", "2020-07-28T04:02:00+00:00", 3)
    row = pilot.signals(cid)["records"][0]
    assert row["source_time_parts"] == {"Date": "07/29/2020", "Time": "0.5"} and row["row"] == 2
    diagnosis = pilot.diagnose(cid)
    current = next(e for e in diagnosis.evidence if e.field == "drive_current_a")
    assert "Date = 07/29/2020 · Time = 0.5" in current.source_ref
    assert "采样日期列 Date（MDY），时刻列 Time" in render_markdown_report(diagnosis)
    assert pilot_store.imported(cid, raw=True)["sensor_csv"] == payload["sensor_csv"]


@pytest.mark.parametrize("date,clock,order,expected", [
    ("03/04/2020", "0", "MDY", "2020-03-04T00:00:00"),
    ("03/04/2020", "0", "DMY", "2020-04-03T00:00:00"),
    ("2020-02-29", "8:17:09.123456", "YMD", "2020-02-29T08:17:09.123456"),
    ("02/29/2020", "1.1574074074074073e-5", "MDY", "2020-02-29T00:00:01"),
    ("02/29/2020", "0.99999999999999999", "MDY", "2020-02-29T23:59:59.999999"),
])
def test_date_order_and_absolute_time_are_explicit(date, clock, order, expected):
    stamp = local_split_timestamp(date, clock, order)
    assert stamp.tzinfo is None and stamp == datetime.fromisoformat(expected)


@pytest.mark.parametrize("date,clock", [
    ("07/29/20", ".5"), ("02/30/2020", "00:00"), ("2020-07-29", "12:00"),
    ("07/29/2020", "24:00"), ("07/29/2020", "-0.5"), ("07/29/2020", "1"),
    ("07/29/2020", "nan"), ("07/29/2020", "12:00Z"), ("07/29/2020", ""),
])
def test_invalid_split_rows_identify_source_row(payload, date, clock):
    payload["sensor_csv"] = f"Date,Time,amps\n{date},{clock},12"
    with pytest.raises(MappingError, match="传感器第 2 行"):
        normalize(Incident.model_validate(payload))


def test_duplicate_after_conversion_and_missing_columns(payload):
    payload["sensor_csv"] += "\n07/29/2020,12:00:00,11"
    with pytest.raises(MappingError, match="第 4 行时间戳重复"):
        normalize(Incident.model_validate(payload))
    payload["sensor_csv"] = payload["sensor_csv"].replace("Date,", "day,", 1)
    with pytest.raises(MappingError, match="传感器文件缺列：Date"):
        normalize(Incident.model_validate(payload))


def test_legacy_profile_snapshot_and_idempotency(payload):
    payload["sensor_csv"] = "Time,amps\n2020-07-29 12:00,16"
    del payload["profile"]["sensor_date"]
    del payload["profile"]["sensor_date_order"]
    item = Incident.model_validate(payload)
    cid = pilot.import_incident(item)["case_id"]
    legacy_profile = item.profile.model_dump(exclude={"sensor_date", "sensor_date_order"})
    saved, = pilot_store.profiles()
    assert saved["id"] == pilot_store.digest(pilot_store.encode(legacy_profile))
    assert "sensor_date" not in pilot_store.imported(cid)["manifest"]["mapping_profile"]
    old_payload = pilot_store.imported(cid, raw=True)
    assert pilot.import_incident(Incident.model_validate(old_payload))["case_id"] == cid
    old_payload["sensor_csv"] = "Time,amps\n0.5,16"
    with pytest.raises(MappingError):
        normalize(Incident.model_validate(old_payload))


def test_split_mapping_requires_explicit_and_distinct_columns(payload):
    p = payload["profile"]
    for replacements in ({"sensor_date_order": None}, {"sensor_date": None}, {"sensor_date": "Time"},
                         {"sensor_date": "amps"}, {"sensor_date_order": "AUTO"}):
        with pytest.raises(ValidationError):
            Incident.model_validate({**payload, "profile": {**p, **replacements}})
