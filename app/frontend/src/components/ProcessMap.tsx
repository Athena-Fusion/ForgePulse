import { ChevronDown } from "lucide-react";
import type { LineStation } from "../lib/lineStatus";

const ORDER = ["unwind", "coater", "dryer1", "dryer2", "tension", "wind"];

export function ProcessMap({ stations }: { stations: Record<string, LineStation> }) {
  const flow = (
    <ol className="process-flow" role="list">
      {ORDER.map((id) => {
        const station = stations[id];
        if (!station) return null;
        return (
          <li key={id} className={`process-node status-${station.status}`}>
            <span className="node-name">{station.name}</span>
            <span className="node-status">
              {station.status === "unknown" ? "未评估" : station.status === "normal" ? "未见异常证据" : station.abnormalLabel}
            </span>
          </li>
        );
      })}
    </ol>
  );
  if (Object.values(stations).every(station => station.status === "unknown")) {
    return (
      <details className="process-map-disclosure">
        <summary><strong>工序异常分布</strong><span>全部工序待评估</span><ChevronDown size={15} aria-hidden="true" /></summary>
        {flow}
      </details>
    );
  }
  return (
    <section className="process-map-card">
      <h3>工序异常分布</h3>
      {flow}
    </section>
  );
}
