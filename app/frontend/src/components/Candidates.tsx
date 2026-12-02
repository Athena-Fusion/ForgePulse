import { AlertTriangle, FileSearch } from "lucide-react";
import type { Diagnosis, RootCauseCandidate } from "../types";
import { ROLE_LABEL, evidenceSourceLabel, translateRankingSummary, translateEvidenceIssue } from "../lib/labels";
import { Section, ScoreBar, MatchScore } from "./Section";
import { EvidenceTags } from "./EvidenceTags";

function CandidateCard({
  candidate,
  index,
  sources,
  onFocus,
}: {
  candidate: RootCauseCandidate;
  index: number;
  sources: Map<string, string>;
  onFocus: (id: string) => void;
}) {
  const groups = new Map<string, string[]>();
  for (const id of candidate.evidence_ids) {
    const source = sources.get(id) ?? "";
    const ids = groups.get(source);
    if (ids) ids.push(id);
    else groups.set(source, [id]);
  }
  return (
    <article className="candidate-row">
      <div className="candidate-heading">
        <span className="rank">#{index + 1}</span>
        <div>
          <div className="candidate-meta">
            <code>{candidate.candidate_id}</code>
            {candidate.fault_mode_id && <code>{candidate.fault_mode_id}</code>}
            <span className={`priority priority-${candidate.priority}`}>{candidate.priority}</span>
            <span>{ROLE_LABEL[candidate.diagnostic_role]}</span>
          </div>
          <h4>{candidate.title_zh ?? candidate.title}</h4>
        </div>
        <MatchScore candidate={candidate} />
      </div>
      <details className="candidate-details">
        <summary>评分依据与证据（{candidate.evidence_ids.length}）</summary>
        {candidate.rationale && <p>{candidate.rationale}</p>}
        {candidate.why_ranked && <p>{translateRankingSummary(candidate.why_ranked)}</p>}
        {candidate.score_breakdown && (
          <div className="score-grid">
            <ScoreBar label="报警" weight={30} value={candidate.score_breakdown.alarm_match} />
            <ScoreBar label="传感器" weight={25} value={candidate.score_breakdown.sensor_correlation} />
            <ScoreBar label="SOP" weight={20} value={candidate.score_breakdown.sop_match} />
            <ScoreBar label="维修记录" weight={15} value={candidate.score_breakdown.maintenance_similarity} />
            <ScoreBar label="现场描述" weight={10} value={candidate.score_breakdown.operator_note_match} />
          </div>
        )}
        {groups.size > 0 ? (
          <dl className="source-evidence">
            {Array.from(groups, ([source, ids]) => (
              <div key={source}>
                <dt title={source}>{source ? evidenceSourceLabel(source) : "来源待核"}</dt>
                <dd><EvidenceTags ids={ids} onFocus={onFocus} /></dd>
              </div>
            ))}
          </dl>
        ) : <p>此候选暂无关联证据。</p>}
      </details>
      {candidate.missing_evidence.length > 0 && (
        <div className="candidate-missing">尚缺：{candidate.missing_evidence.map(translateEvidenceIssue).join("；")}</div>
      )}
    </article>
  );
}

export function Candidates({
  diagnosis,
  onFocus,
}: {
  diagnosis: Diagnosis;
  onFocus: (id: string) => void;
}) {
  const sources = new Map(diagnosis.evidence.map(item => [item.id, item.source]));
  return (
    <Section icon={<FileSearch size={16} />} title="根因与证据">
      <details className="score-guide"><summary>匹配分如何计算</summary>
        <p>报警占 30 分，传感器占 25 分，SOP 占 20 分，维修记录占 15 分，现场描述占 10 分。分项显示取得的分值和该项满分。</p>
        <p>证据不足时上限为 49 分，证据冲突时为 59 分。伴随因素和质量影响的上限分别为 82 和 74 分。分数用于比较规则支持度，现场命中概率尚待标定。</p>
      </details>
      {!diagnosis.root_cause_candidates.length && <p>当前证据不足以列出候选根因。</p>}
      <div className="candidate-list">
        {diagnosis.root_cause_candidates.map((c, i) => (
          <CandidateCard key={c.candidate_id} candidate={c} index={i} sources={sources} onFocus={onFocus} />
        ))}
      </div>
      {diagnosis.downstream_effects.length > 0 && (
        <div className="downstream-block">
          <h4 className="downstream-title">
            <AlertTriangle size={14} />下游影响与质量风险
          </h4>
          <div className="effect-list">
            {diagnosis.downstream_effects.map((item) => (
              <div key={item.candidate_id}>
                <div>
                  <code>{item.candidate_id}</code>
                  <strong>{item.title_zh ?? item.title}</strong>
                </div>
                <EvidenceTags ids={item.evidence_ids} onFocus={onFocus} />
              </div>
            ))}
          </div>
        </div>
      )}
    </Section>
  );
}
