import { labelSignalFields } from "../lib/labels";
import { BarChart3 } from "lucide-react";
import type { Diagnosis } from "../types";

export function DataQuality({ diagnosis }: { diagnosis: Diagnosis }) {
  const dq = diagnosis.data_quality;
  const counts = Object.entries(dq?.sensor_value_counts ?? {});
  const rows = dq?.sensor_rows ?? 0;
  const total = counts.length * rows;
  const valid = counts.reduce((sum, [, count]) => sum + count, 0);
  const partial = counts.filter(([, count]) => count < rows);
  return (
    <section className="data-quality-card section-block">
      <header className="section-header">
        <BarChart3 size={16} />
        <h3>证据完整度</h3>
      </header>
      <div className="section-body">
        {total > 0 && <p className="quality-completeness">已导入采样行中的有效读数 <strong>{valid} / {total}</strong></p>}
        {partial.length > 0 && <details className="quality-completeness">
          <summary>查看 {partial.length} 个缺少读数的点位</summary>
          <ul>{partial.map(([field, count]) => <li key={field}>{labelSignalFields(field)} · {count} / {rows} 行有读数</li>)}</ul>
        </details>}
        <div className="quality-metrics">
          <div><span>传感器行</span><strong>{dq?.sensor_rows ?? "—"}</strong></div>
          <div><span>报警事件</span><strong>{dq?.alarm_source_available === false ? "原件未提供" : dq?.alarm_events ?? "—"}</strong></div>
          <div><span>SOP 章节</span><strong>{dq?.sop_sections ?? "—"}</strong></div>
          <div><span>维修记录</span><strong>{dq?.maintenance_records ?? "—"}</strong></div>
        </div>
      </div>
    </section>
  );
}
