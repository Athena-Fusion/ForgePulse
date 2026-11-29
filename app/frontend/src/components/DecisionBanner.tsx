import { AlertTriangle, ArrowRight, FileSearch } from "lucide-react";
import type { Diagnosis } from "../types";
import { STATUS_LABEL, translateEvidenceIssue, translateRankingSummary } from "../lib/labels";
import { MatchScore } from "./Section";

const REVIEW_MESSAGE = {
  insufficient_evidence: "现有证据不足以确认根因，需先补采关键数据。",
  conflicting_evidence: "报警与传感器证据不一致，维修前须先核验仪表和时间对齐。",
};

export function DecisionBanner({ diagnosis }: { diagnosis: Diagnosis }) {
  const status = diagnosis.diagnosis_status;
  const primary = diagnosis.primary_root_cause;
  const primaryTitle = primary?.title_zh || primary?.title;
  const requiresReview = status === "insufficient_evidence" || status === "conflicting_evidence";
  const showPrimary = primaryTitle && !requiresReview;

  return (
    <section className={`decision-banner status-${status}`} aria-labelledby="diagnosis-finding">
      <div className="decision-heading">
        <div className="decision-judgment">
          <div className="decision-title">
            <h3 id="diagnosis-finding">{showPrimary ? primaryTitle : STATUS_LABEL[status]}</h3>
            {showPrimary && <span className="decision-status">{STATUS_LABEL[status]}</span>}
          </div>
          {requiresReview && <p>{REVIEW_MESSAGE[status]}</p>}
          {requiresReview && primaryTitle && <p className="decision-candidate">待核验的首位候选 · <strong>{primaryTitle}</strong></p>}
          {!requiresReview && !primaryTitle && <p>尚未确定根因。</p>}
          {primary?.why_ranked && <p className="decision-ranking">{translateRankingSummary(primary.why_ranked)}</p>}
        </div>
        {primary && <MatchScore candidate={primary} />}
      </div>
      <div className="decision-meta">
        <dl className="decision-metrics" aria-label="当前诊断统计">
          <div><dt>候选根因</dt><dd>{diagnosis.root_cause_candidates.length}</dd></div>
          <div><dt>证据条目</dt><dd>{diagnosis.evidence.length}</dd></div>
          <div><dt>处置动作</dt><dd>{diagnosis.recommended_actions.length}</dd></div>
        </dl>
        {requiresReview && <a className="work-order-link" href="#case-work-order">查看待核事项 <ArrowRight size={14} aria-hidden="true" /></a>}
      </div>
      {(diagnosis.missing_evidence.length > 0 || diagnosis.conflicting_evidence.length > 0) && (
        <div className="evidence-alerts">
          {diagnosis.missing_evidence.length > 0 && (
            <div className="alert-missing">
              <FileSearch size={14} aria-hidden="true" />
              <span><strong>缺失：</strong>{diagnosis.missing_evidence.map(translateEvidenceIssue).join("；")}</span>
            </div>
          )}
          {diagnosis.conflicting_evidence.length > 0 && (
            <div className="alert-conflicting">
              <AlertTriangle size={14} aria-hidden="true" />
              <span><strong>冲突：</strong>{diagnosis.conflicting_evidence.map(translateEvidenceIssue).join("；")}</span>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
