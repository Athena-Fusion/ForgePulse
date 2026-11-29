"""Replay pre-repair observations from two public reports, without a pilot database.

Select the engine via PYTHONPATH=app/backend (or an extracted release's app/backend).
The digitized points and the two axis conventions are documented in PUBLIC_COATING_REVIEW.md.
"""
import csv
import io
import json
import sys
from dataclasses import asdict
from datetime import datetime, timedelta
from pathlib import Path
from uuid import UUID

from pydantic import ValidationError

# Keep an explicitly selected release on PYTHONPATH ahead of the bundled engine.
sys.path.append(str(Path(__file__).resolve().parents[1] / "app/backend"))
from forgepulse_api.services.diagnosis import DiagnosisAgent
from forgepulse_api.services.handover import recognize
from forgepulse_api.services.line_mapping import Incident, normalize


# Chinese paraphrases of observations; omit the vendors' interventions and causes.
XIAOWEI = "极片横向面密度不均，一侧偏高另一侧偏低，提速后两侧偏差加大。"
VALMET = "纸幅横向跑偏，接纸时发生断纸，横向张力分布偏斜。"

# Bottom-axis ticks of Fig. 11, starting at 23:20:00 and spaced 538 seconds apart.
# Green trace, rounded to whole mm. A hidden trace is missing, not interpolated.
EDGE_MM = (39, 43, 45, None, 52, 36, 41, 37, 38, 41, None, 38, 39, 46, 45,
           51, 52, None, None, 41, 48, 50, 47)


def replay_edge():
    # The chart has no calendar date. This UTC anchor represents elapsed figure
    # time only. Never write this reconstruction into a plant case database.
    origin = datetime(2000, 1, 1)
    rows = io.StringIO()
    writer = csv.writer(rows)
    writer.writerow(["relative_axis", "web_edge"])
    for tick, value in enumerate(EDGE_MM):
        when = origin + timedelta(seconds=tick * 538)
        writer.writerow([when.isoformat(), value])
    try:
        item = Incident(
            request_id=UUID(int=1), title="Valmet figure 11 (figure-relative time)",
            start=origin.isoformat(), end=when.isoformat(), sensor_csv=rows.getvalue(),
            sensor_file="figure11-edge-approx.csv", handover=VALMET,
            profile=dict(line="Valmet case study", station="Coater", recipe="Unpublished",
                         utc_offset="+00:00", sensor_time="relative_axis",
                         points={"web_edge_position_mm": {"column": "web_edge", "unit": "mm"}}),
        )
    except ValidationError as exc:
        # This is an expected coverage gap only for engines predating the field.
        if not any("web_edge_position_mm 不支持单位 mm" in e["msg"] for e in exc.errors()):
            raise
        return {"import_status": "unsupported_edge_position"}
    data, preview = normalize(item)
    result = DiagnosisAgent(data["manifest"]["case_id"], data, reasoning="off").run()
    return dict(import_status="accepted", chart_ticks=preview["sensor_count"],
                visible_ticks=sum(v is not None for v in EDGE_MM),
                status=result.diagnosis_status, candidates=[c.fault_mode_id for c in result.root_cause_candidates],
                primary=result.primary_root_cause.fault_mode_id if result.primary_root_cause else None,
                measurement_checks=[a.title for a in result.recommended_actions if a.type == "collect_data"])


def main():
    print(json.dumps({
        "xiaowei": {"observations": [asdict(o) for o in recognize(XIAOWEI)],
                    "import_status": "no_time_series_in_report"},
        "valmet": {"observations": [asdict(o) for o in recognize(VALMET)], **replay_edge()},
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
