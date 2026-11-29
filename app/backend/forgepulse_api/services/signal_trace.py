"""Page original incident observations in time order without resampling the signals."""
from bisect import bisect_left, bisect_right
from datetime import datetime, timezone
from heapq import merge
from itertools import islice
from operator import itemgetter

from .line_mapping import UNITS, MappingError
from .sensor_analyzer import sampling_continuity

PAGE_SIZE = 200


def signal_trace(
    data: dict, page: int = 1, at: datetime | None = None, alarm_row: int | None = None,
) -> dict:
    manifest = data["manifest"]
    profile = manifest["mapping_profile"]
    sensors, alarms = data["sensor_rows"], data["alarm_rows"]
    sampling_period, _, gaps = sampling_continuity(sensors)
    count = len(sensors) + len(alarms)
    pages = max(1, (count + PAGE_SIZE - 1) // PAGE_SIZE)
    if at is not None:
        if at.tzinfo is None:
            raise MappingError("定位时间应包含 UTC 偏移")
        target = at.astimezone(timezone.utc).isoformat()
        by_time = itemgetter("timestamp")
        alarm_start = bisect_left(alarms, target, key=by_time)
        if alarm_row is None:
            offset = bisect_left(sensors, target, key=by_time) + alarm_start
        else:
            alarm_end = bisect_right(alarms, target, key=by_time)
            found = next((i for i in range(alarm_start, alarm_end) if alarms[i]["source_row"] == alarm_row), None)
            if found is None:
                raise MappingError("对应时刻找不到原始报警行")
            offset = bisect_right(sensors, target, key=by_time) + found
        page = min(pages, offset // PAGE_SIZE + 1)
    if not 1 <= page <= pages:
        raise MappingError("趋势页码超出事故记录范围")
    # Both input files are sorted on import. Stable merging keeps same-time
    # alarms in source order and permits arbitrarily large alarm bursts.
    ordered = merge(sensors, alarms, key=itemgetter("timestamp"))
    start = (page - 1) * PAGE_SIZE
    records = []
    for event in islice(ordered, start, start + PAGE_SIZE):
        stamp = event["timestamp"]
        if "alarm_code" in event:
            records.append(dict(
                kind="alarm", timestamp=stamp, source_time=event.get("source_time"), row=event["source_row"],
                code=event["alarm_code"], raw_code=event["source_code"], message=event["message"],
                status=event["status"], severity=event["severity"],
            ))
        else:
            origin = data["sensor_origins"][stamp]
            records.append(dict(
                kind="sensor", timestamp=stamp, source_time=origin.get("source_time"), row=origin["row"],
                **({"gap_before_seconds": gaps[stamp]} if stamp in gaps else {}),
                **({"source_time_parts": origin["source_time_parts"]} if "source_time_parts" in origin else {}),
                raw=origin["values"], values={
                    field: float(event[field]) if event.get(field) not in ("", None) else None
                    for field in profile["points"]
                },
            ))
    window = manifest["incident_window"]
    available = manifest.get("alarm_source_available", True)
    return {
        "page": page, "pages": pages, "sensor_count": len(sensors), "sampling_period_seconds": sampling_period,
        "alarm_source_available": available,
        "alarm_count": len(alarms) if available else None,
        "start": window["start"] if page == 1 else records[0]["timestamp"],
        "end": window["end"] if page == pages else records[-1]["timestamp"],
        "sensor_file": manifest["files"]["sensors"], "alarm_file": manifest["files"]["alarms"],
        "units": {field: next(iter(UNITS[field])) for field in profile["points"]},
        "records": records,
    }
