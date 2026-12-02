"""Pilot workflow HTTP endpoints."""
import os
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException

from fastapi.responses import PlainTextResponse

from . import __version__
from .services.report_writer import render_markdown_report
from .security import Principal, verify_api_key
from .services import pilot_store as store
from .services.case_loader import load_case_manifest, list_available_cases
from .services.diagnosis import DiagnosisAgent, _load_fault_modes, build_diagnosis
from .services.line_mapping import Incident, Name, PilotModel, Sources, UNITS, csv_data, known_alarm_codes, normalize
from .services.plant_csv import DateOrder, MappingError, local_split_timestamp
from .services.sensor_analyzer import THRESHOLDS
from .services.rehearsal import known_rehearsal
from .services.signal_trace import signal_trace

router = APIRouter(prefix="/pilot")


def access(principal):
    if not store.enabled():
        return "off"
    writable = (not principal.open_mode and principal.role in {"engineer", "admin"}) or (
        principal.open_mode and os.getenv("FORGEPULSE_PILOT_LOCAL_WRITE") == "1")
    return "write" if writable else "read"


def reader(principal: Principal = Depends(verify_api_key)):
    if not store.enabled():
        raise HTTPException(404, "试点存储未启用")
    return principal


def writer(principal: Principal = Depends(reader)):
    if access(principal) != "write":
        raise HTTPException(403, "需要工程师或管理员权限")
    return principal


def manifest_for(case_id):
    data = store.imported(case_id)
    if data is not None:
        return data["manifest"]
    try:
        return load_case_manifest(case_id)
    except FileNotFoundError:
        raise HTTPException(404, "案例不存在")


def diagnose(case_id, reasoning="auto"):
    data = store.imported(case_id)
    if data is not None:
        result = DiagnosisAgent(case_id, data, reasoning="off").run()
        profile = data["manifest"]["mapping_profile"]
        result.mapping_profile = profile
        for ev in result.evidence:
            if ev.field and ev.timestamp:
                original = data["sensor_origins"][ev.timestamp]
                point = profile["points"][ev.field]
                ev.source_ref = f"CSV 行 {original['row']} · {point['column']} = {original['values'][ev.field]} {point['unit']}"
                if original.get("source_time"):
                    ev.source_ref += f" · {original['source_time']}"
        return result
    return build_diagnosis(case_id, reasoning=reasoning)


@router.get("/config")
def config(_: Principal = Depends(reader)):
    return {"profiles": store.profiles(), "fields": {field: {"units": list(units), **THRESHOLDS.get(field, {})}
            for field, units in UNITS.items()}, "alarm_codes": known_alarm_codes(),
            "fault_modes": {m["fault_mode_id"]: m["title_zh"] for m in _load_fault_modes()}}


@router.post("/inspect")
def inspect(files: Sources, _: Principal = Depends(writer)):
    sensors, rows = csv_data(files.sensor_csv, "传感器")
    if not rows:
        raise HTTPException(422, "传感器 CSV 需要至少一条采样")
    return {"known_rehearsal": known_rehearsal(files.sensor_csv, files.alarm_csv),
            "sensors": sensors, "alarms": csv_data(files.alarm_csv, "报警", header_only=True)[0] if files.alarm_csv is not None else [],
            "first": rows[0][1], "last": rows[-1][1]}


class SampleTime(PilotModel):
    date: Name
    time: Name


class SampleWindow(PilotModel):
    sensor_date_order: DateOrder
    first: SampleTime
    last: SampleTime


@router.post("/sample-window")
def sample_window(samples: SampleWindow, _: Principal = Depends(writer)):
    bounds = sorted(local_split_timestamp(sample.date, sample.time, samples.sensor_date_order)
                    for sample in (samples.first, samples.last))
    if bounds[0] == bounds[1]:
        raise MappingError("首末采样时刻相同，请手动填写事故起止时间")
    return {"start": bounds[0].isoformat(), "end": bounds[1].isoformat()}


@router.post("/preview")
def preview(incident: Incident, _: Principal = Depends(writer)):
    _, result = normalize(incident)
    return result


@router.post("/import")
def import_incident(incident: Incident, _: Principal = Depends(writer)):
    data, _ = normalize(incident)
    if data["manifest"]["case_id"] in list_available_cases():
        raise store.Conflict("案例编号与现有案例重复")
    # Check that this exact snapshot can be diagnosed before making it visible.
    DiagnosisAgent(data["manifest"]["case_id"], data, reasoning="off").run()
    return {"case_id": store.save_import(incident, data)}


@router.get("/cases/{case_id}/signals")
def signals(case_id: str, page: int = 1, at: datetime | None = None,
            alarm_row: int | None = None, _: Principal = Depends(reader)):
    data = store.imported(case_id)
    if data is None:
        raise HTTPException(404, "没有导入的点位数据")
    return signal_trace(data, page, at, alarm_row)


@router.get("/cases/{case_id}/source")
def source(case_id: str, _: Principal = Depends(reader)):
    raw = store.imported(case_id, raw=True)
    if raw is None:
        raise HTTPException(404, "没有导入原件")
    return raw


@router.get("/cases/{case_id}/repairs")
def repairs(case_id: str, _: Principal = Depends(reader)):
    try:
        diagnosis = diagnose(case_id, "off")
        manifest = diagnosis.mapping_profile or load_case_manifest(case_id)
    except FileNotFoundError:
        raise HTTPException(404, "案例不存在")
    modes = {c.fault_mode_id for c in [*diagnosis.root_cause_candidates, *diagnosis.downstream_effects]}
    return store.repair_records(case_id, manifest, modes, pilot=bool(diagnosis.mapping_profile))



@router.put("/cases/{case_id}/repairs")
def save_repair(case_id: str, repair: store.Repair, principal: Principal = Depends(writer)):
    if repair.fault_mode_id and repair.fault_mode_id not in {m["fault_mode_id"] for m in _load_fault_modes()}:
        raise HTTPException(422, "未知故障模式")
    try:
        diagnosis = diagnose(case_id, "off")
        manifest = diagnosis.mapping_profile or load_case_manifest(case_id)
    except FileNotFoundError:
        raise HTTPException(404, "案例不存在")
    primary = diagnosis.primary_root_cause
    summary = {
        "version": __version__, "status": diagnosis.diagnosis_status,
        "primary": {"mode": primary.fault_mode_id, "title": primary.title_zh or primary.title,
                    "score": primary.evidence_match_score} if primary else None,
    }
    report = render_markdown_report(diagnosis, origin=store.case_origin(case_id))
    return store.write_repair(case_id, manifest, repair, principal.key_id, diagnosis_record=(summary, report))


@router.get("/cases/{case_id}/repairs/{revision}/report", response_class=PlainTextResponse)
def frozen_repair_report(case_id: str, revision: int, _: Principal = Depends(reader)):
    report = store.saved_diagnosis_report(case_id, revision)
    if report is None:
        raise HTTPException(404, "该版维修记录没有留存诊断原文")
    return PlainTextResponse(report, media_type="text/markdown")
