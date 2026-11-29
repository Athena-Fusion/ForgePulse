export const FIELD_LABEL: Record<string, string> = {
  dryer_zone_1_temp_c: "干燥一区温度",
  dryer_zone_2_temp_c: "干燥二区温度",
  web_tension_n: "卷材张力",
  line_speed_m_min: "线速度",
  fan_frequency_hz: "风机频率",
  drive_current_a: "驱动电流",
  thickness_um: "涂层厚度",
  coat_weight_g_m2: "涂层面密度",
  web_edge_position_mm: "卷材边缘位置",
};
export const ALARM_LABEL: Record<string, string> = {
  timestamp: "时间",
  alarm_code: "报警码",
  severity: "级别",
  message: "描述",
  status: "状态",
};
export interface Point {
  column: string;
  unit: string;
  low?: number | null;
  high?: number | null;
  critical: boolean;
}
export function hasRecipeLimits(point?: Point): point is Point & { low: number; high: number } {
  return point?.low != null && point.high != null && point.low < point.high;
}
export interface Profile {
  line: string;
  station: string;
  recipe: string;
  utc_offset: string;
  sensor_time: string;
  sensor_date?: string | null;
  sensor_date_order?: "YMD" | "MDY" | "DMY" | null;
  points: Record<string, Point>;
  alarm_columns: Record<string, string>;
  alarm_codes: Record<string, string>;
}
export interface Config {
  fields: Record<string, { units: string[]; low?: number; high?: number }>;
  alarm_codes: string[];
  fault_modes: Record<string, string>;
  profiles: { id: string; created: string; profile: Profile; rehearsal_only?: boolean }[];
}
export interface Inspection {
  known_rehearsal?: boolean;
  sensors: string[];
  alarms: string[];
  first: Record<string, string>;
  last: Record<string, string>;
}
export interface MaterialWindow {
  start: string;
  end: string;
}
export interface RollMatch extends MaterialWindow {
  roll_id: string;
  batch: string;
  row: number;
  original_start: string;
  original_end: string;
}
export interface MaterialTrace {
  file: string;
  line: string;
  station: string;
  window: MaterialWindow;
  total_rows: number;
  station_rows: number;
  matches: RollMatch[];
  gaps: MaterialWindow[];
  overlaps: MaterialWindow[];
  end_record_count: number;
}
export type ReferenceKind = "steady" | "normal_changeover";
export interface ObservedValues {
  valid: number;
  missing: number;
  low: number | null;
  median: number | null;
  high: number | null;
}
export interface ReferenceComparison {
  file: string;
  source: string;
  reviewer: string;
  kind: ReferenceKind;
  line: string;
  station: string;
  recipe: string;
  first: string;
  last: string;
  rows: number;
  largest_sample_gap_seconds: number;
  minimum_valid_samples: number;
  points: {
    field: string; column: string; unit: string; reference_column_present: boolean;
    reference: ObservedValues; incident: ObservedValues; outside: number | null;
  }[];
}
export interface Preview {
  reference_comparison?: ReferenceComparison;
  material_trace?: MaterialTrace;
  sensor_count: number;
  alarm_count: number | null;
  alarm_source_available?: boolean;
  sensor_total: number;
  alarm_total: number | null;
  unknown_codes: string[];
  missing_fields: string[];
  unbounded_fields?: string[];
  sensor_preview: Record<string, string>[];
  alarm_preview: Record<string, string>[];
  window: { start: string; end: string };
}
export const emptyProfile = (): Profile => ({
  line: "",
  station: "",
  recipe: "",
  utc_offset: "+08:00",
  sensor_time: "",
  points: {},
  alarm_columns: {},
  alarm_codes: {},
});
