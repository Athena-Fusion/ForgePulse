import { plantTime } from "../lib/plantTime";
import { useState } from "react";
import { Layers3 } from "lucide-react";
import { Section } from "./Section";
import type { MaterialTrace, MaterialWindow } from "../lib/pilot";

function period(span: MaterialWindow, offset: string) {
  const start = plantTime(span.start, offset);
  if (span.start === span.end) return start + "（末次采样）";
  const end = plantTime(span.end, offset);
  return (
    start +
    " 至 " +
    (start.slice(0, 10) === end.slice(0, 10) ? end.slice(11) : end)
  );
}

export function MaterialReview({
  trace,
  offset,
}: {
  trace?: MaterialTrace | null;
  offset: string;
}) {
  const [page, setPage] = useState(0);
  const size = 6;
  const rows = trace?.matches ?? [];
  const lastPage = Math.max(0, Math.ceil(rows.length / size) - 1);
  const current = Math.min(page, lastPage);
  return (
    <Section
      icon={<Layers3 size={16} />}
      title="卷料复核"
      className="material-review"
    >
      {!trace ? (
        <p>本案未附卷料台账，无法定位卷号。</p>
      ) : (
        <>
          <p>
            <strong>
              {new Set(rows.map((r) => r.roll_id)).size} 个卷号与事故窗口相交
            </strong>{" "}
            · {trace.line} / {trace.station}
          </p>
          <p>按同工位的上下卷时间筛查，质量判定需核对检测或取样记录。</p>
          <p className="material-source">
            {trace.file} · 本工位 {trace.station_rows} / {trace.total_rows}{" "}
            条记录 · UTC{offset}
          </p>
          {[
            { windows: trace.gaps, name: "台账空档" },
            { windows: trace.overlaps, name: "多条台账记录重叠" },
          ].map(({ windows, name }) => {
            return (
              windows.length > 0 && (
                <details className="roll-warning" key={name}>
                  <summary>
                    {name} · {windows.length} 段待核对
                  </summary>
                  <ul>
                    {windows.map((w) => (
                      <li key={w.start}>{period(w, offset)}</li>
                    ))}
                  </ul>
                </details>
              )
            );
          })}
          {trace.end_record_count === 0 && (
            <p className="roll-warning">末次采样时刻缺少对应卷号。</p>
          )}
          {trace.end_record_count > 1 && (
            <p className="roll-warning">
              末次采样时刻有多条台账记录，请核对交接。
            </p>
          )}
          {rows.length > 0 && (
            <ul className="material-rolls">
              {rows.slice(current * size, (current + 1) * size).map((r) => (
                <li key={r.row}>
                  <strong>{r.roll_id}</strong>
                  {r.batch && <span>批次 {r.batch}</span>}
                  <p>{period(r, offset)}</p>
                  <details>
                    <summary>台账第 {r.row} 行</summary>
                    <p>
                      上卷 {r.original_start} · 下卷 {r.original_end}
                    </p>
                  </details>
                </li>
              ))}
            </ul>
          )}
          {lastPage > 0 && (
            <nav aria-label="卷料记录翻页" className="roll-pages">
              <button
                type="button"
                className="pilot-link"
                disabled={current === 0}
                onClick={() => setPage(current - 1)}
              >
                上一页
              </button>
              <span>
                {current + 1} / {lastPage + 1}
              </span>
              <button
                type="button"
                className="pilot-link"
                disabled={current === lastPage}
                onClick={() => setPage(current + 1)}
              >
                下一页
              </button>
            </nav>
          )}
        </>
      )}
    </Section>
  );
}
