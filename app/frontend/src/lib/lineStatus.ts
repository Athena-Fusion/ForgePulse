import type { Diagnosis } from "../types";
import { hasRecipeLimits } from "./pilot";

export type StationStatus = "unknown" | "normal" | "warning" | "critical";

export interface LineStation {
  id: string;
  name: string;
  status: StationStatus;
  /** Status text shown when the station is not normal. */
  abnormalLabel?: string;
}

interface StationRule {
  id: string;
  name: string;
  /** Sensor fields that indicate an anomaly at this station. */
  fields?: string[];
  /** Alarm codes raised at this station. */
  alarms?: string[];
  /** Severity when any trigger matches. */
  severity: "warning" | "critical" | "critical-unless-conflict";
  abnormalLabel: string;
}

/**
 * Rule table for mapping evidence (sensor fields + alarm codes) to coating-line
 * station status. Adding a new case/station only requires editing this table,
 * not the component. Derived from the original ForgePulse coating-line model.
 */
const STATION_RULES: StationRule[] = [
  { id: "unwind", name: "放卷", severity: "warning", abnormalLabel: "正常" },
  {
    id: "coater",
    name: "涂布 / QCS",
    fields: ["thickness_um"],
    alarms: ["QCS-318"],
    severity: "warning",
    abnormalLabel: "厚度漂移",
  },
  {
    id: "dryer1",
    name: "干燥一区",
    fields: ["dryer_zone_1_temp_c"],
    alarms: ["DRY-110"],
    severity: "warning",
    abnormalLabel: "温度异常",
  },
  {
    id: "dryer2",
    name: "干燥二区",
    fields: ["dryer_zone_2_temp_c", "fan_frequency_hz"],
    alarms: ["DRY-122", "AIR-305"],
    severity: "critical-unless-conflict",
    abnormalLabel: "温控偏差",
  },
  {
    id: "tension",
    name: "张力驱动",
    fields: ["web_tension_n", "drive_current_a"],
    alarms: ["TEN-204", "DRV-410"],
    severity: "critical",
    abnormalLabel: "张力或驱动异常",
  },
  { id: "wind", name: "收卷", severity: "warning", abnormalLabel: "正常" },
];

/** Compute per-station status from a diagnosis's evidence (rule-table driven). */
export function computeLineStatus(diagnosis: Diagnosis | null): Record<string, LineStation> {
  const result: Record<string, LineStation> = {};
  if (!diagnosis) {
    for (const rule of STATION_RULES) {
      result[rule.id] = { id: rule.id, name: rule.name, status: "unknown" };
    }
    return result;
  }

  // Earlier snapshots stored the alarm lifecycle only in its timeline entry.
  const legacyAlarms = new Map<string, boolean>();
  for (const event of diagnosis.timeline) {
    if (!event.title.startsWith("Alarm ")) continue;
    const cleared = /\(status: (?:recovered|clear|cleared|resolved|return to normal|恢复|已恢复|解除|已解除|消警|复归)\)$/i.test(event.detail);
    for (const id of event.evidence_ids) legacyAlarms.set(id, !cleared);
  }
  const alarmCodes = new Set<string>();
  for (const item of diagnosis.evidence) {
    const supportsOnset = item.alarm_status != null
      ? item.alarm_status !== "recovered"
      : (legacyAlarms.get(item.id) ?? (item.source === "alarm" || item.source === "alarms.csv"));
    if (supportsOnset && item.value) alarmCodes.add(item.value);
  }
  const anomalyFields = new Set(
    diagnosis.evidence.filter(e => e.limit_assessment == null || e.limit_assessment === "exceeded").map((e) => e.field).filter(Boolean) as string[],
  );

  const points = diagnosis.mapping_profile?.points;
  const canJudge = (field: string) => !points || hasRecipeLimits(points[field]);
  const fieldTriggered = (field: string) => canJudge(field) && anomalyFields.has(field);
  const fanHit = alarmCodes.has("AIR-305") || fieldTriggered("fan_frequency_hz");
  const tempHit = alarmCodes.has("DRY-122") || fieldTriggered("dryer_zone_2_temp_c");
  for (const rule of STATION_RULES) {
    const fieldHit = (rule.fields ?? []).some(fieldTriggered);
    const alarmHit = (rule.alarms ?? []).some((a) => alarmCodes.has(a));
    const triggered = fieldHit || alarmHit;
    const missing = diagnosis.data_quality?.missing_fields ?? [];
    const quality = diagnosis.data_quality;
    const counts = quality?.sensor_value_counts;
    const lacksCoverage = !quality || !rule.fields || rule.fields.some(field =>
      missing.includes(field) || !canJudge(field) ||
      (counts != null && (quality.sensor_rows === 0 || counts[field] !== quality.sensor_rows)),
    );
    let status: StationStatus = lacksCoverage ? "unknown" : "normal";
    if (triggered) {
      if (rule.severity === "critical-unless-conflict") {
        status = diagnosis.diagnosis_status === "conflicting_evidence" ? "warning" : "critical";
      } else {
        status = rule.severity;
      }
    }
    result[rule.id] = {
      id: rule.id,
      name: rule.name,
      status,
      abnormalLabel: rule.id === "dryer2" && fanHit
        ? (tempHit ? "温控与风机异常" : "风机异常")
        : rule.abnormalLabel,
    };
  }
  return result;
}
