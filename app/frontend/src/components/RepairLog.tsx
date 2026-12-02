import { useEffect, useRef, useState } from "react";
import { ApiError, AuthenticationRequired, downloadRepairReport, pilotRequest } from "../lib/api";
import type { Config } from "../lib/pilot";
import { ErrorBanner, Loading } from "./Feedback";

import { RepairArchive } from "./RepairArchive";
import {
  RecordText,
  originLabel,
  type RepairOrigin,
  type RepairDraft as Draft,
  type RepairEntry as Entry,
} from "./RepairRecord";

interface Log {
  source: "pilot" | "demo";
  origin?: RepairOrigin;
  history: Entry[];
  related: Entry[];
}
const blank: Draft = {
  status: "unresolved",
  cause: "",
  ruled_out: "",
  action: "",
  verification: "",
  engineer: "",
  fault_mode_id: "",
};
const fieldLabels = {
  status: "调查状态", cause: "实际原因", ruled_out: "已排除的原因", action: "处置经过",
  verification: "恢复验证或待查事项", engineer: "记录工程师", fault_mode_id: "归档故障模式",
} satisfies Record<keyof Draft, string>;
type Field = keyof Draft;
function displayValue(field: Field, value: string, modes: Record<string, string>) {
  if (field === "status") return value === "confirmed" ? "已确认根因" : "待查 / 继续跟踪";
  if (field === "fault_mode_id") return modes[value] || value || "未归类";
  return value || "（空白）";
}
function draftOf(entry?: Entry): Draft {
  if (!entry) return { ...blank };
  const {
    status,
    cause,
    ruled_out,
    action,
    verification,
    engineer,
    fault_mode_id = "",
  } = entry;
  return {
    status,
    cause,
    ruled_out,
    action,
    verification,
    engineer,
    fault_mode_id,
  };
}
export function RepairLog({
  caseId,
  title,
  apiKey,
  writable,
  onSelect,
  onClose,
  onUnauthorized,
}: {
  caseId: string;
  title: string;
  apiKey: string;
  writable: boolean;
  onSelect: (id: string) => void;
  onClose: () => void;
  onUnauthorized: () => void;
}) {
  const [log, setLog] = useState<Log>();
  const [modes, setModes] = useState<Record<string, string>>({});
  const [draft, setDraft] = useState<Draft>(blank);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [stale, setStale] = useState(false);
  const [conflicts, setConflicts] = useState<Field[]>([]);
  const [busy, setBusy] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const reportRequest = useRef<AbortController | null>(null);
  const saveRequest = useRef<AbortController | null>(null);
  const path = "/cases/" + encodeURIComponent(caseId) + "/repairs";
  useEffect(() => {
    const controller = new AbortController();
    const options = { apiKey, signal: controller.signal };
    setError("");
    setLog(undefined);
    setConflicts([]);
    setBusy(false);
    setNotice("");
    Promise.all([
      pilotRequest<Log>(path, options),
      pilotRequest<Config>("/config", options),
    ])
      .then(([data, cfg]) => {
        if (controller.signal.aborted) return;
        setLog(data);
        setModes(cfg.fault_modes);
        setDraft(draftOf(data.history[0]));
        setStale(false);
      })
      .catch((err) => {
        if (controller.signal.aborted) return;
        if (err instanceof AuthenticationRequired) onUnauthorized();
        else setError(err.message);
      });
    return () => {
      controller.abort();
      saveRequest.current?.abort();
      reportRequest.current?.abort();
    };
  }, [path, apiKey, attempt, onUnauthorized]);

  async function exportSavedReport(revision: number) {
    reportRequest.current?.abort();
    const controller = new AbortController();
    reportRequest.current = controller;
    setError("");
    try {
      await downloadRepairReport(caseId, revision, { apiKey, signal: controller.signal });
    } catch (err) {
      if (controller.signal.aborted) return;
      if (err instanceof AuthenticationRequired) onUnauthorized();
      else setError(err instanceof Error ? err.message : "诊断原文下载失败");
    }
  }

  async function refreshRepair(keepEdits: boolean) {
    if (!log || busy) return;
    const controller = new AbortController();
    saveRequest.current = controller;
    setBusy(true);
    setError("");
    try {
      const latest = await pilotRequest<Log>(path, { apiKey, signal: controller.signal });
      if (controller.signal.aborted) return;
      const base = draftOf(log.history[0]);
      const saved = draftOf(latest.history[0]);
      const merged = { ...saved };
      const overlaps: Field[] = [];
      function mergeField<K extends Field>(field: K) {
        if (draft[field] === base[field]) return;
        merged[field] = draft[field];
        if (saved[field] !== base[field] && saved[field] !== draft[field]) overlaps.push(field);
      }
      if (keepEdits) (Object.keys(fieldLabels) as Field[]).forEach(mergeField);
      setLog(latest);
      setDraft(merged);
      setConflicts(overlaps);
      setStale(false);
      setNotice(keepEdits ? "已读取最新版本，核对后可保存。" : "已载入最新维修记录。");
    } catch (err) {
      if (controller.signal.aborted) return;
      if (err instanceof AuthenticationRequired) onUnauthorized();
      else setError(err instanceof Error ? err.message : "读取失败，请重试。");
    } finally {
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  async function save() {
    if (!log || busy || stale || conflicts.length) return;
    const controller = new AbortController();
    saveRequest.current = controller;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const entry = await pilotRequest<Entry>(
        path,
        { apiKey, signal: controller.signal },
        "PUT",
        {
          ...draft,
          expected_revision: log.history[0]?.revision || 0,
        },
      );
      if (controller.signal.aborted) return;
      setLog({
        ...log,
        history: [
          entry,
          ...log.history.filter((item) => item.revision !== entry.revision),
        ],
      });
      setDraft(draftOf(entry));
      setNotice("已保存第 " + entry.revision + " 版维修记录");
    } catch (err) {
      if (controller.signal.aborted) return;
      if (err instanceof AuthenticationRequired) onUnauthorized();
      else {
        setError(err instanceof Error ? err.message : "保存失败");
        setStale(err instanceof ApiError && err.status === 409);
      }
    } finally {
      if (!controller.signal.aborted) setBusy(false);
    }
  }
  return (
    <section className="pilot-panel">
      <header className="pilot-heading">
        <div>
          <span>{title}</span>
          <h2>维修记录与相似案例</h2>
        </div>
        <button className="icon-command" disabled={busy} onClick={onClose}>
          返回诊断
        </button>
      </header>
      {error && (
        <ErrorBanner
          message={error}
          onRetry={!log ? () => setAttempt((n) => n + 1) : undefined}
        />
      )}
      {!log && !error && <Loading label="正在读取维修记录" />}
      {log && (
        <>
          <RepairArchive
            apiKey={apiKey}
            modes={modes}
            initialSource={
              log.source ?? (caseId.startsWith("pilot-") ? "pilot" : "demo")
            }
            revision={log.history[0]?.revision ?? 0}
            onSelect={onSelect}
            onUnauthorized={onUnauthorized}
          />
          <section>
            <h3>已确认的相似案例</h3>
            {!log.related.length ? (
              <p>尚无同产线工位或同故障模式的已确认记录。</p>
            ) : (
              log.related.map((item) => (
                <article className="related-repair" key={item.case_id}>
                  <p>{item.reasons?.join(" · ")}</p>
                  <strong>{item.cause}</strong>
                  <RecordText entry={item} modes={modes} />
                  <button
                    className="pilot-link"
                    onClick={() => onSelect(item.case_id)}
                  >
                    查看来源案例
                  </button>
                </article>
              ))
            )}
          </section>
          <section>
            <h3>本次维修结果</h3>
            {log.origin && <p>案例来源 · {originLabel[log.origin]}</p>}
            {log.history.length > 0 && (
              <div className="repair-history">
                {log.history.map((item) => (
                  <details key={item.revision}>
                    <summary>
                      第 {item.revision} 版 · {item.engineer} ·{" "}
                      {item.status === "confirmed" ? "已确认" : "待查"}
                    </summary>
                    <RecordText entry={item} modes={modes} />
                    {item.diagnosis_at_save && <button type="button" className="pilot-link"
                      onClick={() => void exportSavedReport(item.revision)}>下载该版诊断原文</button>}
                  </details>
                ))}
              </div>
            )}
            {!writable && !log.history.length && <p>尚无维修回填。</p>}
            {writable && (
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  void save();
                }}
              >
                <fieldset disabled={busy}>
                  <div className="pilot-grid">
                    <label>
                      调查状态
                      <select
                        value={draft.status}
                        onChange={(e) =>
                          setDraft({
                            ...draft,
                            status: e.target.value as Draft["status"],
                          })
                        }
                      >
                        <option value="unresolved">待查 / 继续跟踪</option>
                        <option value="confirmed">已确认根因</option>
                      </select>
                    </label>
                    <label>
                      归档故障模式
                      <select
                        value={draft.fault_mode_id}
                        onChange={(e) =>
                          setDraft({ ...draft, fault_mode_id: e.target.value })
                        }
                      >
                        <option value="">库外原因或尚未归类</option>
                        {Object.entries(modes).map(([id, label]) => (
                          <option key={id} value={id}>
                            {label}
                          </option>
                        ))}
                      </select>
                    </label>
                  </div>
                  {(
                    [
                      ["cause", "实际原因"],
                      ["ruled_out", "已排除的原因"],
                      ["action", "处置经过"],
                      ["verification", "恢复验证或待查事项"],
                    ] as const
                  ).map(([k, l]) => (
                    <label key={k}>
                      {l}
                      <textarea
                        required={
                          k === "action" ||
                          k === "verification" ||
                          (k === "cause" && draft.status === "confirmed")
                        }
                        rows={2}
                        maxLength={
                          k === "cause" || k === "ruled_out" ? 2000 : 4000
                        }
                        value={draft[k]}
                        onChange={(e) =>
                          setDraft({ ...draft, [k]: e.target.value })
                        }
                      />
                    </label>
                  ))}
                  <label>
                    记录工程师
                    <input
                      required
                      maxLength={180}
                      value={draft.engineer}
                      onChange={(e) =>
                        setDraft({ ...draft, engineer: e.target.value })
                      }
                    />
                  </label>
                </fieldset>
                {stale && (
                  <div className="repair-choices">
                    <button className="icon-command" type="button" disabled={busy}
                      onClick={() => void refreshRepair(true)}>保留草稿并核对最新记录</button>
                    <button className="pilot-link" type="button" disabled={busy}
                      onClick={() => void refreshRepair(false)}>放弃草稿并读取最新记录</button>
                  </div>
                )}
                {conflicts.map(field => {
                  const latest = log.history[0][field];
                  return (
                    <div key={field} className="repair-conflict" role="group" aria-label={fieldLabels[field] + "版本冲突"}>
                      <strong>{fieldLabels[field]} · 两人都修改了这一项</strong>
                      <p>已保存的第 {log.history[0].revision} 版　{displayValue(field, latest, modes)}</p>
                      <p>我的草稿　{displayValue(field, draft[field], modes)}</p>
                      <div className="repair-choices">
                        <button className="icon-command" type="button" onClick={() => {
                          setConflicts(items => items.filter(item => item !== field));
                        }}>使用我的内容</button>
                        <button className="icon-command" type="button" onClick={() => {
                          setDraft(current => ({ ...current, [field]: latest }));
                          setConflicts(items => items.filter(item => item !== field));
                        }}>使用已保存内容</button>
                      </div>
                    </div>
                  );
                })}
                <footer>
                  <button
                    className="icon-command pilot-primary"
                    disabled={busy || stale || conflicts.length > 0}
                  >
                    {busy ? "正在保存" : "保存维修结果"}
                  </button>
                  <span role="status">{notice}</span>
                </footer>
              </form>
            )}
          </section>
        </>
      )}
    </section>
  );
}
