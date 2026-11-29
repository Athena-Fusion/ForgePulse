"""Intersect an incident with roll occupancy logged at the same line and station."""
from collections import Counter
from datetime import datetime

from ..schemas import MaterialTrace, MaterialWindow, RollMatch
from .plant_csv import MappingError, csv_data, timestamp


HEADERS = {
    "roll": ("卷号", "卷料号", "roll_id"),
    "start": ("上卷时间", "开始时间", "start"),
    "end": ("下卷时间", "结束时间", "end"),
    "batch": ("批次", "批号", "batch_id"),
    "line": ("产线", "line"),
    "station": ("工位", "station"),
}


def append_span(spans, left, right):
    if spans and spans[-1].end == left.isoformat():
        spans[-1].end = right.isoformat()
    else:
        spans.append(MaterialWindow(start=left.isoformat(), end=right.isoformat()))


def trace_material(content: str, filename: str, line: str, station: str, offset: str,
                   start: datetime, end: datetime) -> MaterialTrace:
    headers, rows = csv_data(content, "卷料台账")
    if len(rows) > 5000:
        raise MappingError("单次卷料台账最多 5000 行，请缩小导出范围")
    columns = {}
    for field, aliases in HEADERS.items():
        hits = [h for h in headers if h.casefold() in aliases]
        if len(hits) > 1:
            raise MappingError(f"卷料台账中的{'、'.join(hits)}指向同一字段，请保留一列")
        if hits:
            columns[field] = hits[0]
        elif field in {"roll", "start", "end"}:
            raise MappingError(f"卷料台账缺少列「{aliases[0]}」")

    matches = []
    station_rows = 0
    end_record_count = 0
    changes = Counter({start: 0, end: 0})
    for number, row in rows:
        scope = {k: row[col] for k, col in columns.items() if k in {"line", "station"}}
        if any(not value for value in scope.values()):
            raise MappingError(f"卷料台账第 {number} 行缺少产线或工位标识")
        if scope.get("line", line) != line or scope.get("station", station) != station:
            continue
        station_rows += 1
        roll = row[columns["roll"]]
        raw_start, raw_end = row[columns["start"]], row[columns["end"]]
        if not roll:
            raise MappingError(f"卷料台账第 {number} 行缺少卷号")
        try:
            entered, exited = timestamp(raw_start, offset), timestamp(raw_end, offset)
        except MappingError as exc:
            raise MappingError(f"卷料台账第 {number} 行：{exc}") from exc
        if entered >= exited:
            raise MappingError(f"卷料台账第 {number} 行的下卷时间须晚于上卷时间")
        # The incident includes its last reading. At a handover instant the new roll owns the instant.
        if exited <= start or entered > end:
            continue
        left, right = max(entered, start), min(exited, end)
        changes[left] += 1
        changes[right] -= 1
        if entered <= end < exited:
            end_record_count += 1
        matches.append(RollMatch(roll_id=roll, batch=row.get(columns.get("batch", ""), ""),
                                 row=number, original_start=raw_start, original_end=raw_end,
                                 start=left.isoformat(), end=right.isoformat()))

    gaps, overlaps = [], []
    occupied = 0
    previous = start
    for instant, change in sorted(changes.items()):
        if previous < instant:
            if not occupied:
                append_span(gaps, previous, instant)
            if occupied > 1:
                append_span(overlaps, previous, instant)
        occupied += change
        previous = instant
    return MaterialTrace(file=filename, line=line, station=station,
                         window=MaterialWindow(start=start.isoformat(), end=end.isoformat()),
                         total_rows=len(rows), station_rows=station_rows, end_record_count=end_record_count,
                         matches=sorted(matches, key=lambda m: (datetime.fromisoformat(m.start), m.row)),
                         gaps=gaps, overlaps=overlaps)
