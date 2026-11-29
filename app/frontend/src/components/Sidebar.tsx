import { Factory, Inbox, LoaderCircle, Plus } from "lucide-react";
import type { CaseMeta } from "../types";
import { EmptyState } from "./Feedback";
import { lineLabel } from "../lib/labels";

export function Sidebar({
  cases, selectedCase, displayedCase, listPending = false, onSelectCase, onImport,
}: {
  cases: CaseMeta[];
  selectedCase: string;
  displayedCase: string;
  listPending?: boolean;
  onSelectCase: (id: string) => void;
  onImport?: () => void;
}) {
  const titles = cases.map(item => item.title_zh || item.title || item.case_id);
  const seen = new Set<string>();
  const repeated = new Set<string>();
  for (const title of titles) {
    if (seen.has(title)) repeated.add(title);
    seen.add(title);
  }

  return (
    <aside className="sidebar">
      <div className="brand">
        <Factory size={26} />
        <div><h1>ForgePulse</h1><p>涂布产线证据诊断工作台</p></div>
      </div>
      <nav aria-label="诊断案例">
        <div className="case-nav-heading">
          <h2>诊断案例</h2>
          {onImport && <button type="button" className="case-import" aria-label="导入产线数据" onClick={onImport}><Plus size={15} />导入</button>}
        </div>
        {cases.length ? (
          <>
            <select className="case-picker" aria-label="选择诊断案例" value={selectedCase} onChange={event => onSelectCase(event.target.value)}>
              {cases.map((item, i) => <option key={item.case_id} value={item.case_id}>{titles[i]}{repeated.has(titles[i]) && ` · ${item.case_id}`}</option>)}
            </select>
            <div className="case-list">
              {cases.map((item, i) => {
                const active = selectedCase === item.case_id;
                const pending = active && displayedCase !== selectedCase;
                return (
                  <button key={item.case_id} type="button" className={`case-button${active ? " active" : ""}`}
                    title={`${titles[i]} · ${item.case_id}`}
                    aria-current={displayedCase === item.case_id ? "page" : undefined}
                    onClick={() => onSelectCase(item.case_id)}>
                    <span>{titles[i]}</span>
                    <small>{repeated.has(titles[i]) ? item.case_id : lineLabel(item.line)}</small>
                    {pending && <LoaderCircle size={15} className="case-pending spin" aria-label="正在打开" />}
                  </button>
                );
              })}
            </div>
          </>
        ) : !listPending && <EmptyState icon={<Inbox size={20} />} title="暂无可用案例" hint="请确认数据已就绪" />}
      </nav>
    </aside>
  );
}
