from datetime import datetime, timedelta

import pytest

from forgepulse_api.services.sensor_analyzer import analyze_sensor_data


ZONE = "dryer_zone_2_temp_c"
THICKNESS = "thickness_um"


def measured_rows(seconds, values, field=ZONE):
    base = datetime(2020, 7, 29, 13, 19, 2)
    return [{"timestamp": (base + timedelta(seconds=s)).isoformat(), field: value}
            for s, value in zip(seconds, values, strict=True)]


def test_megtec_cat2_3_decline_is_separated_by_two_unobserved_periods():
    # NEX_CAT2_3, zone 1 upper supply, published worksheet rows 2–19.
    times = [0, 10, 20, 30, 40, 141, 151, 161, 171, 1255, 1265, 1275, 1285, 1295, 1305, 1315, 1325, 1335]
    readings = [87.921, 87.852, 87.626, 87.487, 87.349, 86.498, 86.324, 86.255, 86.22,
                84.797, 84.797, 84.762, 84.727, 84.71, 84.762, 84.866, 84.866, 84.762]
    field = "dryer_zone_1_temp_c"
    rows = measured_rows(times, readings, field)
    result = analyze_sensor_data(rows, {field: None})
    assert result["anomalies"] == []
    assert (result["peak_values"][field]["min"], result["peak_values"][field]["max"]) == (84.71, 87.921)


def test_point_excursion_and_drift_inside_second_segment_survive_but_no_false_overlap():
    rows = measured_rows([0, 10, 20, 30, 180, 190, 200], [0, 1, 2, 2.9, 4, 6, 8])
    for row, thickness in zip(rows, [100, 120, 100, 100, 100, 100, 100], strict=True):
        row[THICKNESS] = thickness
    analysis = analyze_sensor_data(rows, {ZONE: None, THICKNESS: {"low": 95, "high": 105}})
    drift, violation = analysis["anomalies"]
    assert (drift["start_ts"], drift["peak_ts"], drift["delta"]) == (rows[4]["timestamp"], rows[6]["timestamp"], 4)
    assert violation["worst_violation"]["timestamp"] == rows[1]["timestamp"]
    assert analysis["correlated_findings"] == []


@pytest.mark.parametrize("times,drift_expected", [
    ([0, 600, 1200], True),       # Slow but regular sampling.
    ([0, 10, 20, 50], True),     # Exactly three periods.
    ([0, 10, 20, 50.001], False),
    ([0, 10, 1084], False),      # Two incompatible intervals cannot establish a cadence.
    ([0, 1084], False),
])
def test_short_and_borderline_cadences(times, drift_expected):
    values = [10] if len(times) == 2 else [10] * (len(times) - 2) + [12]
    rows = measured_rows(times, [*values, 14])
    result = analyze_sensor_data(rows, {ZONE: {"low": 0, "high": 13}})
    kinds = {a["type"] for a in result["anomalies"]}
    assert ("sustained_drift_up" in kinds) == drift_expected
    assert "threshold_violation" in kinds


def test_ramps_with_overlapping_times_but_separate_excursions_do_not_correlate():
    rows = measured_rows([0, 10, 20, 30], [7, 9, 11, 13])
    for row, value in zip(rows, [12, 10, 8, 6], strict=True):
        row[THICKNESS] = value
    result = analyze_sensor_data(rows, {f: {"low": 0, "high": 10} for f in (ZONE, THICKNESS)})
    assert sum(a["type"].startswith("sustained") for a in result["anomalies"]) == 2
    assert not result["correlated_findings"]
    rows[2][THICKNESS] = 11
    result = analyze_sensor_data(rows, {f: {"low": 0, "high": 10} for f in (ZONE, THICKNESS)})
    assert "at 1 sample times" in result["correlated_findings"][0]["detail"]
