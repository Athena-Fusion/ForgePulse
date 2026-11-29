import { useState } from "react";
import { FileSearch } from "lucide-react";
import type { Diagnosis } from "../types";
import { Section } from "./Section";
import { EvidenceTags } from "./EvidenceTags";
import { evidenceSourceLabel } from "../lib/labels";

export function EvidenceMap({ diagnosis, onFocus }: {
  diagnosis: Diagnosis;
  onFocus: (id: string) => void;
}) {
  const [selection, setSelection] = useState("");
  const candidates = diagnosis.root_cause_candidates;
  const candidate = candidates.find(item => item.candidate_id === selection) ?? candidates[0];
  const linked = new Set(candidate?.evidence_ids);
  const groups = new Map<string, string[]>();
  for (const evidence of diagnosis.evidence) {
    if (!linked.has(evidence.id)) continue;
    const ids = groups.get(evidence.source) ?? [];
    ids.push(evidence.id);
    groups.set(evidence.source, ids);
  }

  return (
    <Section icon={<FileSearch size={16} />} title="诊断因果证据网络图" className="evidence-map-card">
      {candidate ? (
        <>
          <label className="candidate-picker">
            查看候选根因
            <select value={candidate.candidate_id} onChange={event => setSelection(event.target.value)}>
              {candidates.map(item => (
                <option key={item.candidate_id} value={item.candidate_id}>
                  {item.candidate_id} · {item.title_zh || item.title}
                </option>
              ))}
            </select>
          </label>
          <dl className="source-evidence">
            {Array.from(groups, ([source, ids]) => (
              <div key={source}>
                <dt><span className="source-label" title={source}>{evidenceSourceLabel(source)}</span></dt>
                <dd><EvidenceTags ids={ids} onFocus={onFocus} /></dd>
              </div>
            ))}
          </dl>
          {!groups.size && <p>此候选暂无关联证据。</p>}
        </>
      ) : <p>当前案例缺少可关联到候选根因的证据。</p>}
    </Section>
  );
}
