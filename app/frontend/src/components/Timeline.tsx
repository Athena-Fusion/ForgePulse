import { Activity } from "lucide-react";
import type { Diagnosis } from "../types";
import { formatTime } from "../lib/api";
import { plantTime } from "../lib/plantTime";
import { labelSignalFields } from "../lib/labels";
import { Section } from "./Section";
import { EvidenceTags } from "./EvidenceTags";

export function Timeline({
  diagnosis,
  onFocus,
}: {
  diagnosis: Diagnosis;
  onFocus: (id: string) => void;
}) {
  const offset = diagnosis.mapping_profile?.utc_offset;
  return (
    <Section icon={<Activity size={16} />} title="事件时间线">
      {offset && diagnosis.timeline.length > 0 && <p className="timeline-zone">产线时间 UTC{offset}</p>}
      <div className="timeline">
        {diagnosis.timeline.map((item, index) => {
          const local = offset ? plantTime(item.timestamp, offset) : null;
          return (
            <div className="timeline-row" key={`${item.timestamp}-${index}`}>
              <time dateTime={item.timestamp} title={item.timestamp}>
                {local && <small>{local.slice(0, 10)}</small>}
                {local ? local.slice(11) : formatTime(item.timestamp)}
              </time>
              <span className={`severity severity-${item.severity}`}>{item.severity}</span>
              <div>
                <strong>{labelSignalFields(item.title)}</strong>
                <p>{labelSignalFields(item.detail)}</p>
                <EvidenceTags ids={item.evidence_ids} onFocus={onFocus} />
              </div>
            </div>
          );
        })}
      </div>
    </Section>
  );
}
