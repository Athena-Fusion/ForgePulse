import { NotebookPen } from "lucide-react";
import type { Diagnosis } from "../types";
import { Section } from "./Section";
import { EvidenceTags } from "./EvidenceTags";

export function HandoverEvidence({
  diagnosis,
  onFocus,
}: {
  diagnosis: Diagnosis;
  onFocus: (id: string) => void;
}) {
  const notes = diagnosis.evidence.filter((e) => e.source === "交班记录");
  if (!notes.length) return null;
  return (
    <Section icon={<NotebookPen size={16} />} title="交班记录识别">
      <ul className="handover-list">
        {notes.map((note) => (
          <li key={note.id}>
            <span>{note.value || "现场备注"}</span>
            <p>{note.summary}</p>
            <EvidenceTags ids={[note.id]} onFocus={onFocus} />
          </li>
        ))}
      </ul>
    </Section>
  );
}
