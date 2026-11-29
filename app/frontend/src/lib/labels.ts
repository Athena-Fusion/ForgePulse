import type { DiagnosisStatus, DiagnosticRole } from "../types";
import { FIELD_LABEL } from "./pilot";

export const STATUS_LABEL: Record<DiagnosisStatus, string> = {
  confirmed: "证据充分",
  provisional: "暂定诊断",
  insufficient_evidence: "证据不足",
  conflicting_evidence: "证据冲突",
};

export const ROLE_LABEL: Record<DiagnosticRole, string> = {
  equipment_cause: "设备根因",
  coupled_secondary_factor: "伴随因素",
  quality_effect: "下游影响",
};

export const ACTION_LABEL: Record<string, string> = {
  collect_data: "补采数据",
  inspect: "现场检查",
  verify: "核验",
  quality: "质量处置",
  escalate: "升级通知",
  safety: "安全确认",
};

export const OWNER_LABEL: Record<string, string> = {
  equipment_engineer: "设备工程师",
  quality_engineer: "质量工程师",
  production_supervisor: "生产主管",
  safety_reviewer: "安全复核",
};

export const EVIDENCE_SOURCE_LABEL: Record<string, string> = {
  "alarms.csv": "报警记录",
  "sensor_readings.csv": "传感器采样",
  "sop_dryer_tension.md": "干燥与张力 SOP",
  "sop_airflow_temperature.md": "风量与温控 SOP",
  "sop_drive_tension.md": "驱动与张力 SOP",
  "sop_dryer_airflow_verification.md": "干燥段风量核验 SOP",
  "sop_partial_dryer.md": "干燥段 SOP 节选",
  "maintenance_records.md": "维修记录",
  "operator_note.txt": "交班记录",
  "交班记录": "交班记录",
};

export const LINE_LABEL: Record<string, string> = {
  "cell coating line A": "涂布线 A",
  "cell coating line B": "涂布线 B",
  "cell coating line C": "涂布线 C",
};

export const STATION_LABEL: Record<string, string> = {
  "dryer section airflow and temperature control": "干燥段风量与温控",
  "dryer airflow and temperature control": "干燥段风量与温控",
  "drive system and web tension control": "驱动系统与张力控制",
  "dryer section and web tension control": "干燥段与张力控制",
  "dryer section": "干燥段",
  "coating and QCS": "涂布与 QCS",
};

export const DECISION_LABEL: Record<string, string> = {
  continue: "继续",
  continue_with_caution: "谨慎继续",
  confirmed: "证据充分",
  provisional: "暂定诊断",
  insufficient_evidence: "停止确认，补充证据",
  conflicting_evidence: "停止处置，先核验冲突",
};

export function labelSignalFields(value: string) {
  return value.replace(/\b[a-z][a-z0-9]*_[a-z0-9_]+\b/g, field => FIELD_LABEL[field] ?? field);
}

export function evidenceSourceLabel(value: string) {
  return EVIDENCE_SOURCE_LABEL[value] ?? value;
}

export function lineLabel(value: string) {
  return LINE_LABEL[value] ?? value;
}

export function stationLabel(value: string) {
  return STATION_LABEL[value] ?? value;
}

export function translateRankingSummary(value: string) {
  const match = value.match(
    /^Ranked from alarm ([\d.]+)%, sensor ([\d.]+)%, SOP ([\d.]+)%, maintenance ([\d.]+)%, and operator note ([\d.]+)% evidence\.?$/,
  );
  if (!match) return labelSignalFields(value);
  const [, alarm, sensor, sop, maintenance, operator] = match;
  return `报警 ${alarm}% · 传感器 ${sensor}% · SOP ${sop}% · 维修记录 ${maintenance}% · 交班记录 ${operator}%`;
}

export function translateEvidenceIssue(value: string) {
  return labelSignalFields(value)
    .replace("critical sensor field:", "关键传感器字段：")
    .replace("primary sensor anomaly:", "主传感器异常证据：")
    .replace("primary alarm:", "主报警证据：")
    .replace(
      /^alarms favor (.+), while sensor anomalies favor (.+)$/,
      "报警证据支持 $1，但传感器异常支持 $2",
    );
}
