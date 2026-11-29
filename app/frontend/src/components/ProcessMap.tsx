import { ChevronDown, CircleDot, Factory, Flame, Layers, MoveHorizontal, RotateCw } from "lucide-react";
import type { LineStation } from "../lib/lineStatus";

const ICONS: Record<string, typeof Flame> = {
  unwind: CircleDot,
  coater: Layers,
  dryer1: Flame,
  dryer2: Flame,
  tension: MoveHorizontal,
  wind: RotateCw,
};

const ORDER = ["unwind", "coater", "dryer1", "dryer2", "tension", "wind"];

export function ProcessMap({ stations }: { stations: Record<string, LineStation> }) {
  const flow = (
    <div className="process-map-body">
      <div className="process-flow">
        {ORDER.map((id) => {
          const station = stations[id];
          if (!station) return null;
          const Icon = ICONS[id] ?? CircleDot;
          return (
            <div key={id} className={`process-node status-${station.status}`}>
              <Icon size={18} />
              <span className="node-name">{station.name}</span>
              <span className="node-status">
                {station.status === "unknown" ? "未评估" : station.status === "normal" ? "未见异常证据" : station.abnormalLabel}
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
  if (Object.values(stations).every(station => station.status === "unknown")) {
    return (
      <details className="section-block process-map-disclosure">
        <summary><Factory size={16} /><strong>工序异常分布</strong><span>全部工序待评估</span><ChevronDown size={15} /></summary>
        {flow}
      </details>
    );
  }
  return (
    <section className="process-map-card section-block">
      <header className="section-header"><Factory size={16} /><h3>工序异常分布</h3></header>
      {flow}
    </section>
  );
}
