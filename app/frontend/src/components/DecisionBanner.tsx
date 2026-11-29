import type { Diagnosis } from "../types";
import { STATUS_LABEL } from "../lib/labels";
import { percentage } from "../lib/api";

export function DecisionBanner({
  diagnosis,
  summary,
}: {
  diagnosis: Diagnosis;
  summary: string;
}) {
  return (
    <section className={`decision-banner status-${diagnosis.diagnosis_status}`}>
      <div>
        <span>诊断状态</span>
        <strong>{STATUS_LABEL[diagnosis.diagnosis_status]}</strong>
      </div>
      <p>{summary}</p>
      <dl className="decision-metrics" aria-label="当前诊断统计">
        <div><dt>根因候选</dt><dd>{diagnosis.root_cause_candidates.length}</dd></div>
        <div><dt>证据</dt><dd>{diagnosis.evidence.length}</dd></div>
        <div><dt>动作</dt><dd>{diagnosis.recommended_actions.length}</dd></div>
        <div><dt>证据完整度</dt><dd>{diagnosis.data_quality ? percentage(diagnosis.data_quality.completeness_score) : "—"}</dd></div>
      </dl>
      {["insufficient_evidence", "conflicting_evidence"].includes(diagnosis.diagnosis_status) &&
        <a className="work-order-link" href="#case-work-order">查看待核事项</a>}
    </section>
  );
}
