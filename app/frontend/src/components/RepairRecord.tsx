import { STATUS_LABEL } from "../lib/labels";
import type { DiagnosisStatus } from "../types";

export type RepairDraft = {
  status: "confirmed" | "unresolved";
  cause: string;
  ruled_out: string;
  action: string;
  verification: string;
  engineer: string;
  fault_mode_id: string;
};
export interface RepairEntry extends RepairDraft {
  case_id: string;
  revision: number;
  recorded: string;
  diagnosis_at_save?: {
    version: string;
    status: DiagnosisStatus;
    primary: {mode: string; title: string; score: number} | null;
    report_sha256: string;
  };
  reasons?: string[];
  origin?: RepairOrigin;
}

export const originLabel = {
  registered: "注册样例",
  plant: "现场导入",
  rehearsal: "演练导入",
  unmarked: "试点导入（来源未标注）",
};
export type RepairOrigin = keyof typeof originLabel;

export function RecordText({ entry, modes }: { entry: RepairEntry; modes: Record<string, string> }) {
  const saved = entry.diagnosis_at_save;
  const mode = entry.fault_mode_id;
  const title = modes[mode];
  return (
    <dl className="repair-fields">
      {entry.origin && <>
        <dt>案例来源</dt>
        <dd>{originLabel[entry.origin]}</dd>
      </>}
      <dt>保存时的诊断</dt>
      <dd>{saved
        ? <>{STATUS_LABEL[saved.status]} · ForgePulse {saved.version}<br />
            {saved.primary ? `${saved.primary.title} · ${saved.primary.score}/100` : "无首位候选"}</>
        : "历史版本未留存"}</dd>
      <dt>调查结论</dt>
      <dd>
        {entry.status === "confirmed" ? "已确认" : "待查"} ·{" "}
        {entry.cause || "根因待核验"}
      </dd>
      <dt>归档故障模式</dt>
      <dd>{title ? `${mode} · ${title}` : mode || "未选择故障模式"}</dd>
      {entry.ruled_out && (
        <>
          <dt>已排除</dt>
          <dd>{entry.ruled_out}</dd>
        </>
      )}
      <dt>处置经过</dt>
      <dd>{entry.action}</dd>
      <dt>验证与交班</dt>
      <dd>{entry.verification}</dd>
      <dt>记录人</dt>
      <dd>
        {entry.engineer} · {new Date(entry.recorded).toLocaleString("zh-CN")}
      </dd>
    </dl>
  );
}
