import { ClipboardList, Download, RefreshCw } from "lucide-react";
import type { CaseMeta } from "../types";
import { lineLabel, stationLabel } from "../lib/labels";

export function Topbar({
  meta,
  loading,
  canRefresh,
  canExport,
  exporting,
  pendingCaseTitle,
  onRepair,
  onRefresh,
  onExport,
}: {
  meta?: CaseMeta;
  loading: boolean;
  canRefresh: boolean;
  canExport: boolean;
  exporting: boolean;
  pendingCaseTitle?: string;
  onRepair?: () => void;
  onRefresh?: () => void;
  onExport: () => void;
}) {
  return (
    <header className="topbar">
      <div>
        <h2>{meta?.title_zh || meta?.title || "请选择诊断案例"}</h2>
        {meta && <p className="case-context">
          {[lineLabel(meta.line), stationLabel(meta.station), meta.rehearsal && "演练数据"].filter(Boolean).join(" / ")}
          {pendingCaseTitle && <span className="case-switch-note" aria-hidden="true">正在打开「{pendingCaseTitle}」</span>}
        </p>}
      </div>
      <div className="toolbar">
        {onRepair && <button className="icon-command" onClick={onRepair} disabled={!!pendingCaseTitle} aria-label="维修记录与相似案例" title="维修记录与相似案例">
          <ClipboardList size={16} /><span>维修记录</span>
        </button>}
        {onRefresh && <button className="icon-command" onClick={onRefresh} disabled={loading || !canRefresh} title="重新诊断">
          <RefreshCw size={16} className={loading ? "spin" : ""} />
          <span>{loading && !pendingCaseTitle ? "分析中" : "重新诊断"}</span>
        </button>}
        <button className="icon-command" onClick={onExport} disabled={!canExport || exporting} title="导出 Markdown 报告">
          <Download size={16} />
          <span>{exporting ? "正在导出" : "导出报告"}</span>
        </button>
      </div>
    </header>
  );
}
