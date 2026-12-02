"""CSV and plant-local timestamp parsing for pilot imports."""
import csv
import hashlib
import io
import json
import math
import re
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Literal

DateOrder = Literal["YMD", "MDY", "DMY"]
_DATE = re.compile(r"([0-9]{1,4})([-/])([0-9]{1,2})\2([0-9]{1,4})")
_CLOCK = re.compile(r"([0-9]{1,2}):([0-9]{2})(?::([0-9]{2})(?:\.([0-9]{1,6}))?)?")
_NUMBER = re.compile(r"[+]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]{1,3})?")
_DAY_MICROSECONDS = 86_400_000_000


class MappingError(ValueError):
    pass


def csv_data(content, label, *, header_only=False, row_limit=None):
    try:
        reader = csv.reader(io.StringIO(content.lstrip("\ufeff"), newline=""), strict=True)
        fields = [c.strip() for c in next(reader, [])]
        if not fields or not all(fields) or len(fields) != len(set(fields)):
            raise MappingError(f"{label} 的表头为空或有重复列")
        rows = []
        while True:
            first_line = reader.line_num + 1
            row = next(reader, None)
            if row is None:
                break
            if not row or not any(cell.strip() for cell in row):
                continue
            if len(row) != len(fields):
                raise MappingError(f"{label} 第 {first_line} 行的列数与表头不一致")
            rows.append((first_line, dict(zip(fields, (c.strip() for c in row)))))
            if header_only or (row_limit is not None and len(rows) >= row_limit):
                break
    except csv.Error as exc:
        raise MappingError(f"{label} CSV 无法读取：{exc}") from exc
    return fields, rows


def source_table_digest(content: str, label: str, *, expected_rows: int | None = None) -> str | None:
    limit = None if expected_rows is None else expected_rows + 1
    columns, records = csv_data(content, label, row_limit=limit)
    if expected_rows is not None and len(records) != expected_rows:
        return None
    columns.sort()
    digest = hashlib.sha256(json.dumps(columns, ensure_ascii=False).encode())
    # A second export can present the same rows or columns in another order.
    row_hashes = []
    for _, values in records:
        row = json.dumps([values[col] for col in columns], ensure_ascii=False)
        row_hashes.append(hashlib.sha256(row.encode()).digest())
    for row_hash in sorted(row_hashes):
        digest.update(row_hash)
    return digest.hexdigest()


def _as_utc(parsed, offset):
    if parsed.tzinfo is None:
        minutes = int(offset[1:3]) * 60 + int(offset[4:])
        zone = timezone(timedelta(minutes=minutes if offset[0] == "+" else -minutes))
        parsed = parsed.replace(tzinfo=zone)
    return parsed.astimezone(timezone.utc)


def timestamp(text, offset):
    try:
        parsed = datetime.fromisoformat(text.strip().replace("/", "-"))
        return _as_utc(parsed, offset)
    except (ValueError, OverflowError) as exc:
        raise MappingError(f"时间格式无效：{text}") from exc


def local_split_timestamp(date_text: str, clock_text: str, order: DateOrder) -> datetime:
    """Read an explicitly ordered calendar date and a clock or Excel day fraction."""
    match = _DATE.fullmatch(date_text.strip())
    try:
        if match is None:
            raise ValueError
        parts = dict(zip(order, match.group(1, 3, 4)))
        if len(parts["Y"]) != 4 or any(len(parts[k]) > 2 for k in ("M", "D")):
            raise ValueError
        day = datetime(int(parts["Y"]), int(parts["M"]), int(parts["D"]))
    except ValueError as exc:
        raise MappingError(f"日期「{date_text}」不符合 {order} 顺序或不是有效日期，年份须为四位") from exc

    clock = clock_text.strip()
    match = _CLOCK.fullmatch(clock)
    try:
        if match:
            hour, minute, second, fraction = match.groups()
            value = time(int(hour), int(minute), int(second or 0), int((fraction or "").ljust(6, "0")))
            return datetime.combine(day.date(), value)
        if len(clock) > 64 or not _NUMBER.fullmatch(clock):
            raise ValueError
        fraction = Decimal(clock)
        if not 0 <= fraction < 1:
            raise ValueError
        # Keep rounding at midnight inside the supplied calendar date.
        rounded = (fraction * _DAY_MICROSECONDS).to_integral_value(rounding=ROUND_HALF_UP)
        return day + timedelta(microseconds=min(int(rounded), _DAY_MICROSECONDS - 1))
    except (ValueError, InvalidOperation) as exc:
        raise MappingError(f"时刻「{clock_text}」须为有效钟点或 0（含）到 1（不含）的 Excel 当日小数") from exc


def sensor_timestamp(row, profile, label, number):
    try:
        if profile.sensor_date:
            local = local_split_timestamp(row[profile.sensor_date], row[profile.sensor_time], profile.sensor_date_order)
            return _as_utc(local, profile.utc_offset)
        return timestamp(row[profile.sensor_time], profile.utc_offset)
    except (ValueError, OverflowError) as exc:
        raise MappingError(f"{label}第 {number} 行：{exc}") from exc


def mapped_reading(raw, conversion, label, number, column):
    scale, shift = conversion
    try:
        value = float(raw) * scale + shift
        if not math.isfinite(value):
            raise ValueError
        return round(value, 10)
    except ValueError as exc:
        raise MappingError(f"{label}第 {number} 行「{column}」需要有限数值，收到 {raw!r}") from exc
