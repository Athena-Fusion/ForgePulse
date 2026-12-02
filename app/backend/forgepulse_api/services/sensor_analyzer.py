"""Sensor analyzer – threshold and correlation analysis on sensor CSV data."""

from __future__ import annotations

from datetime import datetime
from math import isfinite
from statistics import median
from typing import Any


# Normal operating bands for the coating line golden case
THRESHOLDS: dict[str, dict[str, float]] = {
    "dryer_zone_1_temp_c": {"low": 85.0, "high": 92.0},
    "dryer_zone_2_temp_c": {"low": 85.0, "high": 93.0},
    "web_tension_n":       {"low": 110.0, "high": 130.0},
    "line_speed_m_min":    {"low": 40.0,  "high": 44.0},
    "fan_frequency_hz":    {"low": 45.0,  "high": 50.0},
    "drive_current_a":     {"low": 10.0,  "high": 14.0},
    "thickness_um":        {"low": 98.0,  "high": 104.0},
}


def sampling_continuity(rows: list[dict]) -> tuple[float | None, list[bool], dict[str, float]]:
    """Estimate this export's cadence without assuming a fixed sampling frequency."""
    intervals = []
    previous = None
    for row in rows:
        try:
            current = datetime.fromisoformat(row["timestamp"])
        except (TypeError, ValueError):
            current = None
        try:
            seconds = (current - previous).total_seconds() if previous is not None and current is not None else None
        except TypeError:
            # A change between local and offset-aware time has no defined duration.
            seconds = None
        intervals.append(seconds)
        previous = current

    positive = [s for s in intervals if s is not None and s > 0]
    period = median(positive) if len(positive) >= 2 else None
    if period is not None:
        typical = sum(0.75 * period <= s <= 1.25 * period for s in positive)
        if typical < 2 or typical * 2 <= len(positive):
            period = None
    # Only label a sustained run if at least two intervals support a typical cadence.
    # Three nominal periods allow ordinary jitter and an occasional missed sample.
    continuous = [period is not None and s is not None and 0 < s <= 3 * period for s in intervals]
    gaps = {row["timestamp"]: seconds for row, seconds, joins in zip(rows, intervals, continuous)
            if period is not None and seconds is not None and seconds > 0 and not joins}
    return period, continuous, gaps


def analyze_sensor_data(rows: list[dict[str, str]], thresholds: dict | None = None) -> dict[str, Any]:
    """Run threshold and drift analysis on sensor data.

    Returns a dict with:
      - anomalies: list of per-field anomaly records. A field whose band is None
        is examined for observed drift without evaluating control limits.
      - peak_values: per-field min/max observed
      - correlated_findings: high-level observations linking fields
    """
    if not rows:
        return {"anomalies": [], "peak_values": {}, "correlated_findings": []}

    anomalies: list[dict[str, Any]] = []
    peak_values: dict[str, dict[str, Any]] = {}

    anomaly_times: dict[str, set[str]] = {}
    _, continuous_steps, _ = sampling_continuity(rows)
    for field, band in (thresholds if thresholds is not None else THRESHOLDS).items():
        samples = []
        for index, row in enumerate(rows):
            raw = row.get(field)
            if raw is None or raw == "":
                continue
            value = float(raw)
            if not isfinite(value):
                raise ValueError(f"{field} must be a finite number")
            samples.append((index, row["timestamp"], value))
        if not samples:
            continue
        vals = [sample[2] for sample in samples]
        times: set[str] = set()
        anomaly_times[field] = times

        vmin, vmax = min(vals), max(vals)
        peak_values[field] = {
            "min": vmin,
            "max": vmax,
            "min_ts": samples[vals.index(vmin)][1],
            "max_ts": samples[vals.index(vmax)][1],
        }

        # Keep both extremes so a larger low excursion cannot hide an overload.
        violations_by_side = {"high": [], "low": []}
        if band is not None:
            for i, v in enumerate(vals):
                if v > band["high"]:
                    violations_by_side["high"].append({"timestamp": samples[i][1], "value": v, "direction": "high"})
                elif v < band["low"]:
                    violations_by_side["low"].append({"timestamp": samples[i][1], "value": v, "direction": "low"})

        for side, violations in violations_by_side.items():
            if not violations:
                continue
            # Correlation uses actual simultaneous excursions, not the entire ramp.
            times.update(item["timestamp"] for item in violations)
            extreme_value = max if side == "high" else min
            anomalies.append({
                "field": field,
                "type": "threshold_violation",
                "limit_assessment": "exceeded",
                "threshold_low": band["low"],
                "threshold_high": band["high"],
                "violation_count": len(violations),
                "first_violation": violations[0],
                "worst_violation": extreme_value(violations, key=lambda item: item["value"]),
            })

        # Keep the strongest contiguous drift in each direction. A missing
        # reading, timestamp gap, plateau, or reversal ends the run.
        strongest = {}
        run_start = 0
        direction = 0
        for i in range(1, len(samples)):
            step = vals[i] - vals[i - 1]
            if not continuous_steps[samples[i][0]] or samples[i][0] != samples[i - 1][0] + 1 or step == 0:
                run_start, direction = i, 0
                continue
            sign = 1 if step > 0 else -1
            if direction != sign:
                run_start, direction = i - 1, sign
            delta = vals[i] - vals[run_start]
            if i - run_start >= 2 and abs(delta) > 3.0:
                previous = strongest.get(sign)
                if previous is None or abs(delta) > abs(previous[0]):
                    strongest[sign] = (delta, run_start, i)
        for sign, (delta, start, end) in strongest.items():
            extreme = "peak" if sign > 0 else "trough"
            if band is None:
                assessment = "no_limits"
            elif all(band["low"] <= value <= band["high"] for value in (vals[start], vals[end])):
                # The run is strictly monotonic, so its endpoints bound every reading.
                assessment = "within_limits"
            else:
                assessment = "exceeded"
            anomalies.append({
                "field": field,
                "limit_assessment": assessment,
                "type": "sustained_drift_up" if sign > 0 else "sustained_drift_down",
                "start_value": vals[start],
                "start_ts": samples[start][1],
                f"{extreme}_value": vals[end],
                "delta": round(delta, 2),
                f"{extreme}_ts": samples[end][1],
            })

    pairs = [
        ("dryer_zone_2_temp_c", "thickness_um", "thickness_drift_correlated_with_temperature"),
        ("dryer_zone_2_temp_c", "web_tension_n", "tension_oscillation_correlated_with_temperature"),
        ("web_tension_n", "thickness_um", "thickness_drift_correlated_with_tension"),
        ("fan_frequency_hz", "dryer_zone_2_temp_c", "fan_frequency_drift_with_temperature"),
    ]
    correlated_findings = []
    for first, second, observation in pairs:
        overlap = anomaly_times.get(first, set()) & anomaly_times.get(second, set())
        if overlap:
            correlated_findings.append({
                "observation": observation,
                "detail": f"{first} and {second} have overlapping anomalies at {len(overlap)} sample times.",
                "fields": [first, second],
            })

    return {
        "anomalies": anomalies,
        "peak_values": peak_values,
        "correlated_findings": correlated_findings,
    }
