import { useEffect, useState } from "react";
import { AuthenticationRequired, pilotRequest } from "../lib/api";
import { ErrorBanner, Loading } from "./Feedback";
import { RecordText, type RepairEntry } from "./RepairRecord";
import "./RepairArchive.css";

type Source = "pilot" | "demo";
type Status = "" | "confirmed" | "unresolved";
interface Location {
  line: string;
  station: string;
}
interface Result {
  source: Source;
  total: number;
  locations: Location[];
  items: (RepairEntry & Location & { title: string })[];
}
interface Filters extends Location {
  source: Source;
  status: Status;
  q: string;
  offset: number;
}

const pageSize = 15;
const sourceLabel = { pilot: "试点案例", demo: "演示案例" };

export function RepairArchive({
  apiKey,
  modes,
  initialSource,
  revision,
  onSelect,
  onUnauthorized,
}: {
  apiKey: string;
  modes: Record<string, string>;
  initialSource: Source;
  revision: number;
  onSelect: (id: string) => void;
  onUnauthorized: () => void;
}) {
  const [open, setOpen] = useState(false);
  const [filters, setFilters] = useState<Filters>({
    source: initialSource,
    status: "",
    q: "",
    line: "",
    station: "",
    offset: 0,
  });
  const [keyword, setKeyword] = useState("");
  const [result, setResult] = useState<{ requestKey: string; data: Result }>();
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  const path =
    "/repairs?" +
    new URLSearchParams({
      ...filters,
      offset: String(filters.offset),
      limit: String(pageSize),
    }).toString();

  const requestKey = path + "#" + revision;

  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    setError("");
    pilotRequest<Result>(path, { apiKey, signal: controller.signal })
      .then((data) => {
        if (controller.signal.aborted) return;
        if (filters.offset && filters.offset >= data.total) {
          setFilters((previous) => ({
            ...previous,
            offset: Math.max(
              0,
              Math.floor((data.total - 1) / pageSize) * pageSize,
            ),
          }));
        } else {
          setResult({ requestKey, data });
        }
      })
      .catch((err) => {
        if (controller.signal.aborted) return;
        if (err instanceof AuthenticationRequired) onUnauthorized();
        else setError(err instanceof Error ? err.message : "读取维修记录失败");
      });
    return () => controller.abort();
  }, [apiKey, path, requestKey, filters.offset, open, retry, onUnauthorized]);

  function filter(change: Partial<Filters>) {
    setFilters((previous) => ({ ...previous, offset: 0, ...change }));
  }
  const data = result?.requestKey === requestKey ? result.data : undefined;
  const locations =
    result?.data.source === filters.source ? result.data.locations : [];
  const lines = [...new Set(locations.map((location) => location.line))];
  const stations = [
    ...new Set(
      locations
        .filter((location) => !filters.line || location.line === filters.line)
        .map((location) => location.station),
    ),
  ];
  const range =
    data && data.total > 0
      ? `${filters.offset + 1}–${filters.offset + data.items.length} / ${data.total} 宗`
      : "";

  return (
    <section className="repair-archive">
      <h3>
        <button
          className="repair-archive-toggle"
          type="button"
          aria-expanded={open}
          onClick={() => setOpen(!open)}
        >
          <span>检索维修记录</span>
          <span aria-hidden="true">{open ? "−" : "+"}</span>
        </button>
      </h3>
      {open && (
        <>
          <form
            onSubmit={(event) => {
              event.preventDefault();
              filter({ q: keyword.trim() });
            }}
          >
            <div className="repair-archive-filters">
              <label>
                案例来源
                <select
                  value={filters.source}
                  onChange={(event) =>
                    filter({
                      source: event.target.value as Source,
                      line: "",
                      station: "",
                    })
                  }
                >
                  <option value="pilot">试点案例</option>
                  <option value="demo">演示案例</option>
                </select>
              </label>
              <label>
                记录状态
                <select
                  value={filters.status}
                  onChange={(event) =>
                    filter({ status: event.target.value as Status })
                  }
                >
                  <option value="">全部状态</option>
                  <option value="unresolved">待查</option>
                  <option value="confirmed">已确认</option>
                </select>
              </label>
              <label>
                筛选产线
                <select
                  value={filters.line}
                  onChange={(event) =>
                    filter({ line: event.target.value, station: "" })
                  }
                >
                  <option value="">全部产线</option>
                  {lines.map((line) => (
                    <option key={line}>{line}</option>
                  ))}
                </select>
              </label>
              <label>
                筛选工位
                <select
                  value={filters.station}
                  onChange={(event) => filter({ station: event.target.value })}
                >
                  <option value="">全部工位</option>
                  {stations.map((station) => (
                    <option key={station}>{station}</option>
                  ))}
                </select>
              </label>
            </div>
            <div className="repair-archive-search">
              <label>
                关键词
                <input
                  type="search"
                  value={keyword}
                  maxLength={120}
                  placeholder="案例、原因、处置或工程师"
                  onChange={(event) => setKeyword(event.target.value)}
                />
              </label>
              <button className="icon-command" type="submit">
                搜索
              </button>
            </div>
          </form>
          {error ? (
            <ErrorBanner
              message={error}
              onRetry={() => setRetry((n) => n + 1)}
            />
          ) : !data ? (
            <Loading label="正在检索维修记录" />
          ) : (
            <>
              <p className="repair-archive-count" role="status">
                {sourceLabel[data.source]} · {range || "0 宗"} ·
                每宗显示最新结论
              </p>
              {!data.total && (
                <p>
                  {filters.q ||
                  filters.status ||
                  filters.line ||
                  filters.station
                    ? "没有符合当前条件的维修记录。"
                    : "该来源尚无维修回填。"}
                </p>
              )}
              {data.items.map((item) => (
                <article key={item.case_id} className="repair-archive-item">
                  <div className="repair-archive-head">
                    <strong>{item.title}</strong>
                    <span data-status={item.status}>
                      {item.status === "confirmed" ? "已确认" : "待查"}
                    </span>
                  </div>
                  <p>
                    {item.line} · {item.station} · 第 {item.revision} 版
                  </p>
                  <p>{item.cause || item.verification}</p>
                  <details>
                    <summary>展开处置与验证</summary>
                    <RecordText entry={item} modes={modes} />
                  </details>
                  <button
                    className="pilot-link"
                    type="button"
                    onClick={() => onSelect(item.case_id)}
                  >
                    打开来源案例
                  </button>
                </article>
              ))}
              {data.total > pageSize && (
                <div className="repair-archive-pages">
                  <button
                    className="icon-command"
                    disabled={filters.offset === 0}
                    onClick={() =>
                      filter({ offset: Math.max(0, filters.offset - pageSize) })
                    }
                  >
                    上一页
                  </button>
                  <button
                    className="icon-command"
                    disabled={filters.offset + data.items.length >= data.total}
                    onClick={() =>
                      filter({ offset: filters.offset + pageSize })
                    }
                  >
                    下一页
                  </button>
                </div>
              )}
            </>
          )}
        </>
      )}
    </section>
  );
}
