"""Compare an engineer-reviewed historical run with observed incident readings."""
from datetime import datetime
from math import isfinite
from typing import TYPE_CHECKING, Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .plant_csv import MappingError, csv_data, mapped_reading, sensor_timestamp

if TYPE_CHECKING:
    from .line_mapping import Profile

Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=180)]
RunKind = Literal["steady", "normal_changeover"]
MIN_SAMPLES = 3
KIND_LABEL = {"steady": "稳定生产", "normal_changeover": "正常换卷"}
SCOPE = {"line": "产线", "station": "工位", "recipe": "配方"}


class ReferenceSource(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file: Label
    csv: str = Field(min_length=1, max_length=8_000_000)
    source: Label
    reviewer: Label
    kind: RunKind
    line: Label
    station: Label
    recipe: Label
    confirmed: Literal[True]


class ObservedValues(BaseModel):
    valid: int
    missing: int
    low: float | None
    median: float | None
    high: float | None


class PointContrast(BaseModel):
    field: str
    column: str
    unit: str
    reference_column_present: bool
    reference: ObservedValues
    incident: ObservedValues
    outside: int | None


class ReferenceComparison(BaseModel):
    file: str
    source: str
    reviewer: str
    kind: RunKind
    line: str
    station: str
    recipe: str
    first: str
    last: str
    rows: int
    largest_sample_gap_seconds: float
    minimum_valid_samples: int
    points: list[PointContrast]


def observed(values, rows):
    if not values:
        return ObservedValues(valid=0, missing=rows, low=None, median=None, high=None)
    ordered = sorted(values)
    middle = len(ordered) // 2
    median = ordered[middle]
    if not len(ordered) % 2:
        lower = ordered[middle - 1]
        summed = lower + median
        median = summed / 2 if isfinite(summed) else lower / 2 + median / 2
    return ObservedValues(valid=len(values), missing=rows-len(values), low=ordered[0],
                          median=median, high=ordered[-1])


def compare_reference(source: ReferenceSource, profile: "Profile", units: dict, start: datetime,
                      incident_rows: list[dict]) -> ReferenceComparison:
    headers, rows = csv_data(source.csv, "参考段")
    for key, label in SCOPE.items():
        if getattr(source, key) != getattr(profile, key):
            raise MappingError(f"参考段{label}与本次事故不一致，请选择同工况来源")
    if profile.sensor_time not in headers:
        raise MappingError(f"参考段缺少采样时间列「{profile.sensor_time}」")
    if profile.sensor_date and profile.sensor_date not in headers:
        raise MappingError(f"参考段缺少采样日期列「{profile.sensor_date}」")
    # When the export identifies its own line, station or recipe, verify every such
    # column. In files without those columns the signed declaration is the source.
    scope_columns = {h: key for key, label in SCOPE.items() for h in headers if h.casefold() in (key, label)}
    values = {field: [] for field in profile.points}
    instants = set()
    for number, row in rows:
        for col, key in scope_columns.items():
            if row[col] != getattr(source, key):
                raise MappingError(f"参考段第 {number} 行的「{col}」与审核归属不符")
        instant = sensor_timestamp(row, profile, "参考段", number)
        if instant >= start:
            raise MappingError(f"参考段第 {number} 行须早于事故开始")
        if instant in instants:
            raise MappingError(f"参考段第 {number} 行的时间戳重复")
        instants.add(instant)
        for field, point in profile.points.items():
            raw = row.get(point.column, "")
            if raw:
                values[field].append(mapped_reading(raw, units[field][point.unit], "参考段", number, point.column))
    if not any(len(v) >= MIN_SAMPLES for v in values.values()):
        raise MappingError(f"参考段至少一个已映射点位须有 {MIN_SAMPLES} 个不同时刻的有效读数")
    times = sorted(instants)
    points = []
    for field, point in profile.points.items():
        ref = observed(values[field], len(rows))
        readings = [float(row[field]) for row in incident_rows if row[field] != ""]
        sample = observed(readings, len(incident_rows))
        outside = None
        if ref.valid >= MIN_SAMPLES and readings:
            outside = sum(v < ref.low or v > ref.high for v in readings)
        points.append(PointContrast(field=field, column=point.column, unit=next(iter(units[field])),
                                    reference_column_present=point.column in headers,
                                    reference=ref, incident=sample, outside=outside))
    return ReferenceComparison(**source.model_dump(exclude={"csv", "confirmed"}), first=times[0].isoformat(),
                               last=times[-1].isoformat(), rows=len(rows), minimum_valid_samples=MIN_SAMPLES,
                               largest_sample_gap_seconds=max((b-a).total_seconds() for a, b in zip(times, times[1:])),
                               points=points)


def report_lines(comparison: ReferenceComparison) -> list[str]:
    def stats(sample):
        if not sample.valid:
            return f"无有效读数，缺 {sample.missing} 条"
        return f"{sample.low:g}–{sample.high:g}（中位 {sample.median:g}，有效 {sample.valid}，缺 {sample.missing}）"

    lines = ["## 同配方历史参考段",
             f"{comparison.line} / {comparison.station} / {comparison.recipe} · {KIND_LABEL[comparison.kind]}",
             f"来源 {comparison.source} · 文件 {comparison.file} · 审核人 {comparison.reviewer}",
             f"参考采样 {comparison.first} 至 {comparison.last}（UTC），共 {comparison.rows} 条，最大相邻间隔 {comparison.largest_sample_gap_seconds:g} 秒。",
             f"使用实际采样的极值和中位数。每个点位至少需要 {comparison.minimum_valid_samples} 条参考读数才计算越界数。参考范围仅描述该样本，工艺控制限和诊断分均独立。"]
    for p in comparison.points:
        result = "未提供参考列" if not p.reference_column_present else "有效读数不足"
        if p.outside is not None:
            result = f"{p.outside}/{p.incident.valid} 条"
        lines.append(f"- {p.column}（{p.unit}）：参考 {stats(p.reference)}；事故 {stats(p.incident)}；超出参考实测范围 {result}。")
    return [*lines, ""]
