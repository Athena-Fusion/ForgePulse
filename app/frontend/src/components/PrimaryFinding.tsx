import { AlertTriangle, FileSearch } from "lucide-react";
import type { Diagnosis } from "../types";
import { translateEvidenceIssue, translateRankingSummary } from "../lib/labels";

import { MatchScore } from "./Section";

export function PrimaryFinding({ diagnosis }: { diagnosis: Diagnosis }) {
  const primary = diagnosis.primary_root_cause;
  const hasAlerts =
    diagnosis.missing_evidence.length > 0 || diagnosis.conflicting_evidence.length > 0;
  return (
    <>
      {primary && (
        <div className="primary-finding-compact">
          <div>
            <span>{diagnosis.diagnosis_status === "confirmed" ? "主根因" : "待核验的首位候选"}</span>
            <h4>{primary.title_zh ?? primary.title}</h4>
            <p>{translateRankingSummary(primary.why_ranked)}</p>
          </div>
          <MatchScore candidate={primary} />
        </div>
      )}

      {hasAlerts && (
        <section className="evidence-alerts">
          {diagnosis.missing_evidence.length > 0 && (
            <div className="alert-missing">
              <FileSearch size={14} />
              <span>
                <strong>缺失：</strong>
                {diagnosis.missing_evidence.map(translateEvidenceIssue).join("；")}
              </span>
            </div>
          )}
          {diagnosis.conflicting_evidence.length > 0 && (
            <div className="alert-conflicting">
              <AlertTriangle size={14} />
              <span>
                <strong>冲突：</strong>
                {diagnosis.conflicting_evidence.map(translateEvidenceIssue).join("；")}
              </span>
            </div>
          )}
        </section>
      )}
    </>
  );
}
