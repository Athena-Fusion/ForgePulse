"""Normalize plant exports using an immutable line/recipe mapping."""
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, StringConstraints, model_validator

from .diagnosis import _load_fault_modes
from .rehearsal import known_rehearsal
from .plant_csv import DateOrder, MappingError, csv_data, mapped_reading, sensor_timestamp, timestamp
from .material_trace import trace_material
from .reference_run import ReferenceSource, compare_reference

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=180)]
TextFile = Annotated[str, Field(max_length=8_000_000)]
ALARM_KEYS = ("timestamp", "alarm_code", "severity", "message", "status")
# Input unit -> (scale, offset) into the canonical unit (first key).
UNITS = {
    "dryer_zone_1_temp_c": {"°C": (1, 0), "°F": (5/9, -32*5/9), "K": (1, -273.15)},
    "dryer_zone_2_temp_c": {"°C": (1, 0), "°F": (5/9, -32*5/9), "K": (1, -273.15)},
    "web_tension_n": {"N": (1, 0), "kN": (1000, 0), "kgf": (9.80665, 0)},
    "line_speed_m_min": {"m/min": (1, 0), "m/s": (60, 0)},
    "fan_frequency_hz": {"Hz": (1, 0), "kHz": (1000, 0)},
    "drive_current_a": {"A": (1, 0), "mA": (0.001, 0)},
    "thickness_um": {"µm": (1, 0), "mm": (1000, 0)},
    "coat_weight_g_m2": {"g/m²": (1, 0), "mg/cm²": (10, 0), "g/m2": (1, 0), "mg/cm2": (10, 0)},
    "web_edge_position_mm": {"mm": (1, 0), "µm": (0.001, 0)},
}


class PilotModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Point(PilotModel):
    column: Name
    unit: Name
    low: FiniteFloat | None = None
    high: FiniteFloat | None = None
    critical: bool = False


class Profile(PilotModel):
    line: Name
    recipe: Name
    station: Name
    utc_offset: str = Field(default="+08:00", pattern=r"^[+-](?:0\d|1[0-3]):[0-5]\d$|^[+-]14:00$")
    sensor_time: Name
    sensor_date: Name | None = None
    sensor_date_order: DateOrder | None = None
    points: dict[str, Point] = Field(min_length=1, max_length=len(UNITS))
    alarm_columns: dict[str, str] = Field(default_factory=dict)
    alarm_codes: dict[Name, Name] = Field(default_factory=dict, max_length=500)

    @model_validator(mode="after")
    def check_columns(self):
        columns = {self.sensor_time}
        if (self.sensor_date is None) != (self.sensor_date_order is None):
            raise ValueError("分列时间须同时指定日期列和年月日顺序")
        if self.sensor_date:
            if self.sensor_date == self.sensor_time:
                raise ValueError("日期列和时刻列须为不同列")
            columns.add(self.sensor_date)
        for field, point in self.points.items():
            if field not in UNITS or point.unit not in UNITS[field]:
                raise ValueError(f"{field} 不支持单位 {point.unit}")
            if (point.low is None) != (point.high is None):
                raise ValueError(f"{field} 配方上下限须同时填写，或同时留空以仅查看实测值")
            if point.low is not None and point.low >= point.high:
                raise ValueError(f"{field} 下限须小于上限")
            if point.column in columns:
                raise ValueError(f"传感器列重复映射：{point.column}")
            columns.add(point.column)
        cols = [v for v in self.alarm_columns.values() if v]
        if (set(self.alarm_columns) - set(ALARM_KEYS) or len(set(cols)) != len(cols)
                or (cols and not (self.alarm_columns.get("timestamp") and self.alarm_columns.get("alarm_code")))):
            raise ValueError("报警时间和编码必须映射，各字段应使用不同的列")
        known = known_alarm_codes()
        if set(self.alarm_codes.values()) - set(known):
            raise ValueError("报警别名的目标须是故障库中的标准码")
        return self


class Sources(PilotModel):
    sensor_csv: TextFile
    alarm_csv: TextFile | None = None
    sensor_file: Name = "sensor.csv"
    alarm_file: Name | None = None

    @model_validator(mode="after")
    def alarm_attachment(self):
        if self.alarm_csv is None:
            if self.alarm_file is not None:
                raise ValueError("已指定报警文件名，请提供文件内容或移除该附件")
        elif self.alarm_file is None:
            self.alarm_file = "alarms.csv"
        return self


class MaterialLedger(PilotModel):
    file: Name = "卷料台账.csv"
    csv: TextFile


class Incident(Sources):
    reference_run: ReferenceSource | None = None
    data_source: Literal["plant", "rehearsal"] | None = None
    material_ledger: MaterialLedger | None = None
    request_id: UUID
    title: Name
    start: Name
    end: Name
    profile: Profile
    handover: str = Field(default="", max_length=16000)
    sop: str = Field(default="", max_length=250000)
    maintenance: str = Field(default="", max_length=250000)


def known_alarm_codes():
    return sorted({c for mode in _load_fault_modes() for c in mode["related_alarm_codes"]})


def normalize(incident: Incident):
    source = incident.data_source
    if known_rehearsal(incident.sensor_csv, incident.alarm_csv):
        if source == "plant":
            raise MappingError("提交的 CSV 与内置演练相同，请选择演练数据或导入现场文件")
        source = "rehearsal"
    p = incident.profile
    start, end = (timestamp(v, p.utc_offset) for v in (incident.start, incident.end))
    if start >= end:
        raise MappingError("事故结束时间须晚于开始时间")
    sensors, sensor_rows = csv_data(incident.sensor_csv, "传感器")
    alarm_available = incident.alarm_csv is not None
    if alarm_available and not (p.alarm_columns.get("timestamp") and p.alarm_columns.get("alarm_code")):
        raise MappingError("请映射报警文件的时间列和编码列")
    alarms, alarm_rows = csv_data(incident.alarm_csv, "报警") if alarm_available else ([], [])
    for label, headers, required in (
        ("传感器", sensors, [p.sensor_time, *([p.sensor_date] if p.sensor_date else []),
                              *(point.column for point in p.points.values())]),
        ("报警", alarms, [v for v in p.alarm_columns.values() if v and alarm_available]),
    ):
        missing = set(required) - set(headers)
        if missing:
            raise MappingError(f"{label}文件缺列：{', '.join(sorted(missing))}")

    normalized = []
    origins = {}
    seen = set()
    for number, row in sensor_rows:
        t = sensor_timestamp(row, p, "传感器", number)
        if t in seen:
            raise MappingError(f"传感器第 {number} 行时间戳重复")
        seen.add(t)
        entry = {"timestamp": t.isoformat()}
        for field, point in p.points.items():
            raw = row[point.column]
            if not raw:
                entry[field] = ""
                continue
            value = mapped_reading(raw, UNITS[field][point.unit], "传感器", number, point.column)
            entry[field] = str(value)
        if start <= t <= end:
            normalized.append(entry)
            origin = {"row": number, "source_time": row[p.sensor_time], "values": {k: row[v.column] for k, v in p.points.items()}}
            if p.sensor_date:
                parts = {p.sensor_date: row[p.sensor_date], p.sensor_time: row[p.sensor_time]}
                origin.update(source_time_parts=parts, source_time=" · ".join(f"{key} = {value}" for key, value in parts.items()))
            origins[entry["timestamp"]] = origin
    if not normalized:
        raise MappingError("事故时间窗内没有传感器记录，请核对时间及 UTC 偏移")
    events = []
    unknown = set()
    known = set(known_alarm_codes())
    for number, row in alarm_rows:
        event = {k: row.get(p.alarm_columns.get(k), "") for k in ALARM_KEYS}
        try:
            t = timestamp(event["timestamp"], p.utc_offset)
        except MappingError as exc:
            raise MappingError(f"报警第 {number} 行：{exc}") from exc
        if not start <= t <= end:
            continue
        code = event["alarm_code"]
        if not code:
            raise MappingError(f"报警第 {number} 行缺少报警码")
        event["alarm_code"] = p.alarm_codes.get(code, code)
        if event["alarm_code"] not in known:
            unknown.add(code)
        event["severity"] = {"警告":"warning", "严重":"major", "紧急":"critical", "提示":"info"}.get(
            event["severity"], event["severity"].lower())
        event["source_row"] = number
        event["source_code"] = code
        event["source_time"] = event["timestamp"]
        event["timestamp"] = t.isoformat()
        events.append(event)
    normalized.sort(key=lambda row: datetime.fromisoformat(row["timestamp"]))
    events.sort(key=lambda row: datetime.fromisoformat(row["timestamp"]))
    missing = [field for field in p.points if not any(row[field] for row in normalized)]
    case_id = "pilot-" + incident.request_id.hex
    manifest = {
        "case_id": case_id, "title": incident.title, "title_zh": incident.title,
        "line": p.line, "station": p.station, "industry": "battery manufacturing",
        "operator_note": incident.handover, "mapping_profile": p.model_dump(exclude_none=True),
        "incident_window": {"start": start.isoformat(), "end": end.isoformat()},
        "expected_sensor_fields": list(p.points),
        "critical_evidence_fields": [field for field, point in p.points.items() if point.critical],
        "thresholds": {field: {"low": point.low, "high": point.high} if point.low is not None else None
                       for field, point in p.points.items()},
        "files": {"sensors": incident.sensor_file, "alarms": incident.alarm_file,
                  "sop": "SOP", "maintenance_records": "维修记录"},
    }
    if source is not None:
        manifest["data_source"] = source
    if not alarm_available:
        manifest["alarm_source_available"] = False
    data = dict(manifest=manifest, sensor_rows=normalized, alarm_rows=events,
                sop_text=incident.sop, maintenance_text=incident.maintenance, sensor_origins=origins)
    preview = dict(sensor_count=len(normalized), alarm_source_available=alarm_available,
                   alarm_count=len(events) if alarm_available else None, sensor_total=len(sensor_rows),
                   alarm_total=len(alarm_rows) if alarm_available else None, unknown_codes=sorted(unknown), missing_fields=missing,
                   sensor_preview=normalized[:3], alarm_preview=events[:3], window=manifest["incident_window"],
                   unbounded_fields=[field for field, band in manifest["thresholds"].items() if band is None])
    if incident.material_ledger:
        ledger = incident.material_ledger
        trace = trace_material(ledger.csv, ledger.file, p.line, p.station, p.utc_offset, start, end)
        manifest["material_trace"] = trace.model_dump()
        preview["material_trace"] = manifest["material_trace"]
    if incident.reference_run:
        comparison = compare_reference(incident.reference_run, p, UNITS, start, normalized)
        manifest["reference_comparison"] = comparison.model_dump()
        preview["reference_comparison"] = manifest["reference_comparison"]
    return data, preview
