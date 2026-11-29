import { ChevronDown, ChevronRight } from "lucide-react";
import type { ReactNode } from "react";
import type { Evidence, RootCauseCandidate } from "../types";
import { percentage } from "../lib/api";
import { evidenceSourceLabel } from "../lib/labels";

export function Section({
  icon,
  title,
  children,
  className = "",
}: {
  icon: ReactNode;
  title: string;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={`section-block ${className}`.trim()}>
      <header className="section-header">
        {icon}
        <h3>{title}</h3>
      </header>
      <div className="section-body">{children}</div>
    </section>
  );
}

export function MatchScore({ candidate }: { candidate: RootCauseCandidate }) {
  return <strong className="match-score"><small>证据匹配分</small>{candidate.evidence_match_score ?? Math.round(candidate.confidence * 100)}<small> / 100</small></strong>;
}

export function ScoreBar({ label, value, weight }: { label: string; value: number; weight: number }) {
  return (
    <div className="score-row">
      <span>{label}</span>
      <div className="score-track">
        <div className="score-fill" style={{ width: percentage(value) }} />
      </div>
      <strong>{Math.round(value * weight * 10) / 10}/{weight}</strong>
    </div>
  );
}

export function EvidenceItem({
  evidence,
  open,
  focused,
  onToggle,
}: {
  evidence: Evidence;
  open: boolean;
  focused: boolean;
  onToggle: () => void;
}) {
  return (
    <article id={`evidence-${evidence.id}`} className={`evidence-item${focused ? " focused" : ""}`}>
      <button className="evidence-toggle" onClick={onToggle} aria-expanded={open}>
        {open ? <ChevronDown size={16} /> : <ChevronRight size={16} />}
        <code>{evidence.id}</code>
        <span title={evidence.source}>{evidenceSourceLabel(evidence.source)}</span>
      </button>
      {open && (
        <dl className="evidence-detail">
          {evidence.timestamp && (
            <>
              <dt>时间</dt>
              <dd>{evidence.timestamp}</dd>
            </>
          )}
          {evidence.field && (
            <>
              <dt>字段</dt>
              <dd><code>{evidence.field}</code></dd>
            </>
          )}
          {evidence.value && (
            <>
              <dt>值</dt>
              <dd>{evidence.value}</dd>
            </>
          )}
          {evidence.source_ref && <><dt>原始位置</dt><dd>{evidence.source_ref}</dd></>}
          <dt>摘要</dt>
          <dd>{evidence.summary}</dd>
        </dl>
      )}
    </article>
  );
}
