import { useEffect, useRef, useState } from "react";
import { pilotRequest, AuthenticationRequired } from "../lib/api";
import { ALARM_LABEL, FIELD_LABEL, emptyProfile, hasRecipeLimits } from "../lib/pilot";
import type { Config, Inspection, Point, Preview, Profile } from "../lib/pilot";
import { RawFile } from "./RawFile";
import { ReferenceReview, ReferenceInput, type ReferenceDraft } from "./ReferenceRun";
import { MaterialReview } from "./MaterialReview";
import { ErrorBanner } from "./Feedback";

import rehearsal from "../lib/coating-rehearsal.json";

function columns(values: string[]) {
  return values.map((value) => (
    <option key={value} value={value}>
      {value}
    </option>
  ));
}

export function LineImport({
  apiKey,
  onClose,
  onImported,
  onUnauthorized,
}: {
  apiKey: string;
  onClose: () => void;
  onImported: (id: string) => void;
  onUnauthorized: () => void;
}) {
  const [step, setStep] = useState(1);
  const [dataSource, setDataSource] = useState<"" | "plant" | "rehearsal">("");
  const [config, setConfig] = useState<Config>();
  const [inspection, setInspection] = useState<Inspection>();
  const [profile, setProfile] = useState<Profile>(emptyProfile);
  const [template, setTemplate] = useState("");
  const saved = config?.profiles.find(p => p.id === template);
  const sameScope = saved && saved.profile.line === profile.line && saved.profile.station === profile.station
    && saved.profile.recipe === profile.recipe;
  const [aliases, setAliases] = useState("");
  const [sources, setSources] = useState({
    sensor_csv: "",
    alarm_csv: "",
    sensor_file: "sensor.csv",
    alarm_file: "alarms.csv",
  });
  const [alarmUnavailable, setAlarmUnavailable] = useState(false);
  const sourceFiles = alarmUnavailable ? { ...sources, alarm_csv: null, alarm_file: null } : sources;
  const [incident, setIncident] = useState({
    title: "",
    start: "",
    end: "",
    handover: "",
    sop: "",
    maintenance: "",
  });
  const [reference, setReference] = useState<ReferenceDraft | null>(null);
  useEffect(() => {
    setReference(current => current?.confirmed ? {...current, confirmed: false} : current);
  }, [profile]);
  const [ledger, setLedger] = useState({file: "卷料台账.csv", csv: ""});
  const [preview, setPreview] = useState<Preview>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [requestId] = useState(() => {
    const bytes = crypto.getRandomValues(new Uint8Array(16));
    bytes[6] = (bytes[6] & 15) | 64;
    bytes[8] = (bytes[8] & 63) | 128;
    return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
  });
  const current = useRef<AbortController | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => () => current.current?.abort(), []);
  useEffect(() => {
    heading.current?.focus();
  }, [step]);
  const field = (key: keyof typeof incident, value: string) =>
    setIncident((prev) => ({ ...prev, [key]: value }));
  const setting = <K extends keyof Profile>(key: K, value: Profile[K]) =>
    setProfile((prev) => ({ ...prev, [key]: value }));
  const point = (key: string, value: Point) =>
    setProfile((prev) => ({
      ...prev,
      points: { ...prev.points, [key]: value },
    }));

  function useTemplate(value: string) {
    setTemplate(value);
    const selected = config?.profiles.find((p) => p.id === value)?.profile;
    if (selected) {
      setProfile({...selected, points: Object.fromEntries(Object.entries(selected.points).map(
        ([key, p]) => [key, {...p, low: null, high: null}]))});
      setAliases(
        Object.entries(selected.alarm_codes)
          .map(([a, b]) => a + "=" + b)
          .join("\n"),
      );
    }
  }
  function example() {
    setAlarmUnavailable(false);
    setDataSource("rehearsal");
    setReference(null);
    setSources({
      sensor_csv: rehearsal.sensor_csv,
      alarm_csv: rehearsal.alarm_csv,
      sensor_file: "演练温度张力.csv",
      alarm_file: "演练报警.csv",
    });
    setIncident({
      title: "演练 · 换卷后二区温度与张力异常",
      start: "2026-01-12 08:00",
      end: "2026-01-12 08:06",
      handover: "换卷后张力波动，二区温度偏高。风机未见异常，清辊后恢复。",
      sop: "",
      maintenance: "",
    });
    setAliases("T02=DRY-122");
    setLedger({ file: "演练卷料台账.csv", csv: [
      "卷号,批次,上卷时间,下卷时间",
      "DEMO-A,演练批次,2026-01-12 07:30,2026-01-12 08:03",
      "DEMO-B,演练批次,2026-01-12 08:03,2026-01-12 08:30",
    ].join("\n") });
    setInspection(undefined);
    setTemplate("");
    setError("");
    setProfile({
      ...emptyProfile(),
      line: "演练线",
      station: "干燥二区",
      recipe: "演练配方",
    });
  }

  async function useSampleWindow() {
    if (!inspection) return;
    const { first, last } = inspection;
    const { sensor_date, sensor_date_order, sensor_time } = profile;
    if (!sensor_date) {
      setIncident(i => ({ ...i, start: first[sensor_time], end: last[sensor_time] }));
      return;
    }
    const controller = new AbortController();
    current.current = controller;
    setBusy(true);
    setError("");
    try {
      const window = await pilotRequest<{start: string; end: string}>(
        "/sample-window", { apiKey, signal: controller.signal }, "POST", {
          sensor_date_order, first: {date: first[sensor_date], time: first[sensor_time]},
          last: {date: last[sensor_date], time: last[sensor_time]},
        });
      if (!controller.signal.aborted) setIncident(i => ({ ...i, ...window }));
    } catch (err) {
      if (!controller.signal.aborted) {
        if (err instanceof AuthenticationRequired) onUnauthorized();
        else setError(err instanceof Error ? err.message : "无法读取首末采样时间");
      }
    } finally {
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  async function next() {
    const controller = new AbortController();
    current.current = controller;
    const options = { apiKey, signal: controller.signal };
    setBusy(true);
    setError("");
    try {
      if (step === 1) {
        const [cfg, ins] = await Promise.all([
          pilotRequest<Config>("/config", options),
          pilotRequest<Inspection>("/inspect", options, "POST", sourceFiles),
        ]);
        if (controller.signal.aborted) return;
        setConfig(cfg);
        const builtin = ins.known_rehearsal ?? (sources.sensor_csv === rehearsal.sensor_csv && sources.alarm_csv === rehearsal.alarm_csv);
        setInspection({...ins, known_rehearsal: builtin});
        if (builtin) setDataSource("rehearsal");
        else if (inspection?.known_rehearsal) setDataSource("");
        const suggest = (headers: string[], ...names: string[]) =>
          headers.find((h) => names.includes(h)) || "";
        const sensorTime = suggest(
          ins.sensors,
          "timestamp",
          "时间",
          "采样时间",
          "Time",
          "time",
        );
        const firstTime = ins.first[sensorTime] || "";
        const dateColumn = /^\d{1,2}:|^(?:0?\.\d+|0)$/.test(firstTime)
          ? suggest(ins.sensors, "Date", "date", "日期", "采样日期") : "";
        const points: Record<string, Point> = {};
        for (const [key, def] of Object.entries(cfg.fields)) {
          const column = suggest(
            ins.sensors,
            key,
            FIELD_LABEL[key],
            FIELD_LABEL[key].replace("干燥", ""),
          );
          if (column)
            points[key] = {
              column,
              unit: def.units[0],
              low: builtin ? def.low : null,
              high: builtin ? def.high : null,
              critical: false,
            };
        }
        const sameHeaders =
          inspection &&
          builtin === inspection.known_rehearsal &&
          JSON.stringify([ins.sensors, ins.alarms]) ===
            JSON.stringify([inspection.sensors, inspection.alarms]);
        if (inspection?.known_rehearsal && !builtin) setTemplate("");
        if ((!template && !sameHeaders) || (inspection?.known_rehearsal && !builtin))
          setProfile((p) => ({
            ...p,
            sensor_time: sensorTime,
            sensor_date: dateColumn || undefined,
            sensor_date_order: undefined,
            points,
            alarm_columns: Object.fromEntries(
              Object.keys(ALARM_LABEL).map((k) => [
                k,
                suggest(ins.alarms, k, ALARM_LABEL[k]),
              ]),
            ),
          }));
        setIncident((i) => ({
          ...i,
          start: i.start || (!dateColumn && firstTime) || "",
          end: i.end || (!dateColumn && ins.last[sensorTime]) || "",
        }));
        setStep(2);
      } else {
        for (const [fieldName, p] of Object.entries(profile.points)) {
          if ((p.low != null || p.high != null) && !hasRecipeLimits(p)) {
            throw new Error(`${FIELD_LABEL[fieldName]}的配方限值须成对填写，且下限小于上限。仅观察时请将两项留空。`);
          }
        }
        const alarm_codes: Record<string, string> = {};
        for (const row of aliases
          .split(/\r?\n/)
          .map((r) => r.trim())
          .filter(Boolean)) {
          const parts = row.split("=").map((r) => r.trim());
          if (
            parts.length !== 2 ||
            !parts.every(Boolean) ||
            Object.hasOwn(alarm_codes, parts[0])
          )
            throw new Error("每行填写一个唯一的 现场报警码=标准码");
          alarm_codes[parts[0]] = parts[1];
        }
        const body = {
          ...sourceFiles,
          ...incident,
          ...(reference ? { reference_run: reference } : {}),
          ...(ledger.csv.trim() ? {material_ledger: ledger} : {}),
          request_id: requestId,
          data_source: dataSource,
          profile: { ...profile, alarm_codes: alarmUnavailable ? {} : alarm_codes,
            alarm_columns: alarmUnavailable ? {} : profile.alarm_columns },
        };
        if (step === 2) {
          const result = await pilotRequest<Preview>(
            "/preview",
            options,
            "POST",
            body,
          );
          if (!controller.signal.aborted) {
            setPreview(result);
            setStep(3);
          }
        } else {
          const result = await pilotRequest<{ case_id: string }>(
            "/import",
            options,
            "POST",
            body,
          );
          if (!controller.signal.aborted) onImported(result.case_id);
        }
      }
    } catch (err) {
      if (!controller.signal.aborted) {
        if (err instanceof AuthenticationRequired) onUnauthorized();
        else setError(err instanceof Error ? err.message : "导入失败");
      }
    } finally {
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  return (
    <section className="pilot-panel">
      <header className="pilot-heading">
        <div>
          <span>产线数据导入 · {step}/3</span>
          <h2 ref={heading} tabIndex={-1}>
            {["选择数据文件", "配置产线映射", "核对导入预览"][step - 1]}
          </h2>
        </div>
        <button className="icon-command" disabled={busy} onClick={onClose}>
          返回工作台
        </button>
      </header>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void next();
        }}
      >
        <fieldset disabled={busy}>
          {step === 1 && (
            <>
              <p>
                选择事故时段的传感器文件，可附同一时段的报警导出。支持 UTF-8、GB18030
                编码和逗号分隔。
              </p>
              <div className="pilot-grid">
                <RawFile
                  label="传感器"
                  value={sources.sensor_csv}
                  onChange={(sensor_csv, name) =>
                    setSources((s) => ({
                      ...s,
                      sensor_csv,
                      sensor_file: name || s.sensor_file,
                    }))
                  }
                />
                <div>
                <label>
                  <input type="checkbox" checked={alarmUnavailable}
                    onChange={e => setAlarmUnavailable(e.target.checked)} /> 暂未取得报警文件
                </label>
                {!alarmUnavailable && <RawFile
                  label="报警"
                  value={sources.alarm_csv}
                  onChange={(alarm_csv, name) =>
                    setSources((s) => ({
                      ...s,
                      alarm_csv,
                      alarm_file: name || s.alarm_file,
                    }))
                  }
                />}
                </div>
              </div>
              <details className="roll-import">
                <summary>附上卷料台账（可选）{ledger.csv.trim() && " · 已填入"}</summary>
                <p>必需列为卷号、上卷时间、下卷时间。可附批次、产线、工位。混合产线或工位的台账请保留对应标识列，单工位台账按本次映射归属。</p>
                <RawFile label="卷料台账" value={ledger.csv} onChange={(csv, name) => setLedger(p => ({csv, file: name || p.file}))}/>
              </details>
              <button className="pilot-link" type="button" onClick={example}>
                填入涂布线演练数据
              </button>
            </>
          )}
          {step === 2 && config && inspection && (
            <>
              {config.profiles.length > 0 && (
                <label>
                  复用已保存的映射
                  <select
                    value={template}
                    onChange={(e) => useTemplate(e.target.value)}
                  >
                  <option value="">当前映射</option>
                    {config.profiles.map((x) => (
                      <option key={x.id} value={x.id}>
                        {x.profile.line} · {x.profile.station} ·{" "}
                        {x.profile.recipe} · {x.id.slice(0, 8)}{x.rehearsal_only ? " · 演练" : ""}
                      </option>
                    ))}
                  </select>
                </label>
              )}
              <div className="pilot-grid compact">
                {(
                  [
                    ["line", "产线"],
                    ["station", "工位"],
                    ["recipe", "配方"],
                  ] as const
                ).map(([k, l]) => (
                  <label key={k}>
                    {l}
                    <input
                      value={profile[k]}
                      required
                      onChange={(e) => setting(k, e.target.value)}
                    />
                  </label>
                ))}
              </div>
              <h3>传感器点位</h3>
              <label>
                采样时间列
                <select
                  required
                  value={profile.sensor_time}
                  onChange={(e) => setting("sensor_time", e.target.value)}
                >
                  <option value="">选择列</option>
                  {columns(inspection.sensors.filter(c => c !== profile.sensor_date))}
                </select>
              </label>
              <div className="pilot-grid compact">
                <label>
                  单独的采样日期列
                  <select value={profile.sensor_date || ""} onChange={e => {
                    const column = e.target.value;
                    setProfile(p => ({ ...p, sensor_date: column || undefined, sensor_date_order: undefined }));
                  }}>
                    <option value="">日期已在时间列中</option>
                    {columns(inspection.sensors.filter(c => c !== profile.sensor_time))}
                  </select>
                </label>
                {profile.sensor_date && <label>
                  日期顺序
                  <select required value={profile.sensor_date_order || ""} onChange={e => setting(
                    "sensor_date_order", (e.target.value || undefined) as Profile["sensor_date_order"])}>
                    <option value="">按原表选择</option>
                    <option value="YMD">年 / 月 / 日</option>
                    <option value="MDY">月 / 日 / 年</option>
                    <option value="DMY">日 / 月 / 年</option>
                  </select>
                </label>}
              </div>
              <p>
                {inspection.known_rehearsal ? "本次演练已填入示例配方限值。" : "上下限留空时仅观察实测值和趋势。"}
                核对配方后，按字段标明的单位填写一对限值。勾选关键点位后，缺测会影响诊断结论。
              </p>
              <div className="point-list">
                {Object.entries(config.fields).map(([k, def]) => {
                  const pt = profile.points[k] || {
                    column: "",
                    unit: def.units[0],
                    low: inspection.known_rehearsal ? def.low : null,
                    high: inspection.known_rehearsal ? def.high : null,
                    critical: false,
                  };
                  const label = FIELD_LABEL[k];
                  const savedPoint = saved?.profile.points[k];
                  return (
                    <div className="point-row" key={k}>
                      <label>
                        {label}
                        <select
                          value={pt.column}
                          onChange={(e) => {
                            if (e.target.value)
                              point(k, { ...pt, column: e.target.value });
                            else {
                              const points = { ...profile.points };
                              delete points[k];
                              setting("points", points);
                            }
                          }}
                        >
                          <option value="">未映射</option>
                          {columns(inspection.sensors)}
                        </select>
                      </label>
                      {pt.column && (
                        <>
                          <label>
                            原单位
                            <select
                              aria-label={label + "原单位"}
                              value={pt.unit}
                              onChange={(e) =>
                                point(k, { ...pt, unit: e.target.value })
                              }
                            >
                              {columns(def.units)}
                            </select>
                          </label>
                          {(["low", "high"] as const).map((limit) => (
                            <label key={limit}>
                              {limit === "low" ? "下限" : "上限"} (
                              {def.units[0]})
                              <input
                                type="number"
                                step="any"
                                required={pt[limit === "low" ? "high" : "low"] != null}
                                aria-label={label + (limit === "low" ? "下限" : "上限")}
                                value={pt[limit] ?? ""}
                                placeholder="未提供"
                                onChange={(e) =>
                                  point(k, {
                                    ...pt,
                                    [limit]: e.target.value === "" ? null : e.target.valueAsNumber,
                                  })
                                }
                              />
                            </label>
                          ))}
                          <label className="pilot-check">
                            <input
                              type="checkbox"
                              checked={pt.critical}
                              onChange={(e) =>
                                point(k, { ...pt, critical: e.target.checked })
                              }
                            />
                            关键点位
                          </label>
                          {sameScope && hasRecipeLimits(savedPoint) && savedPoint.column === pt.column
                            && pt.low == null && pt.high == null && (!saved?.rehearsal_only || inspection.known_rehearsal) && (
                            <button type="button" className="pilot-link saved-limit" onClick={() =>
                              point(k, {...pt, low: savedPoint.low, high: savedPoint.high})}>
                              采用已核对的模板限值 {savedPoint.low}–{savedPoint.high} {def.units[0]}
                            </button>
                          )}
                        </>
                      )}
                    </div>
                  );
                })}
              </div>
              {!alarmUnavailable && <>
              <h3>报警列与报警码</h3>
              <div className="pilot-grid compact">
                {Object.entries(ALARM_LABEL).map(([k, l]) => (
                  <label key={k}>
                    报警{l}列
                    <select
                      required={k === "timestamp" || k === "alarm_code"}
                      value={profile.alarm_columns[k] || ""}
                      onChange={(e) =>
                        setting("alarm_columns", {
                          ...profile.alarm_columns,
                          [k]: e.target.value,
                        })
                      }
                    >
                      <option value="">选择列</option>
                      {columns(inspection.alarms)}
                    </select>
                  </label>
                ))}
              </div>
              <label>
                报警码别名
                <textarea
                  rows={2}
                  value={aliases}
                  onChange={(e) => setAliases(e.target.value)}
                  placeholder="T02=DRY-122"
                />
              </label>
              <p>
                可映射的标准码：{config.alarm_codes.join("、")}
                。同名标准码可直接使用。
              </p>
              </>}
              <h3>事故与交班资料</h3>
              {inspection?.known_rehearsal && <p>{alarmUnavailable ? "采样 CSV 匹配内置演练。" : "两份 CSV 匹配内置演练。"}导入现场文件后可选择现场数据。</p>}
              <label>数据来源
                <select required value={dataSource} onChange={e => setDataSource(e.target.value as typeof dataSource)}>
                  <option value="">选择来源</option>
                  <option value="plant" disabled={inspection?.known_rehearsal}>现场数据</option>
                  <option value="rehearsal">演练数据</option>
                </select>
              </label>
              <label>
                案例名称
                <input
                  required
                  value={incident.title}
                  onChange={(e) => field("title", e.target.value)}
                />
              </label>
              <div className="pilot-grid compact">
                {(
                  [
                    ["start", "开始时间"],
                    ["end", "结束时间"],
                  ] as const
                ).map(([k, l]) => (
                  <label key={k}>
                    {l}
                    <input
                      required
                      value={incident[k]}
                      onChange={(e) => field(k, e.target.value)}
                      placeholder="2026-01-12 08:00"
                    />
                  </label>
                ))}
                <label>
                  无时区时间的 UTC 偏移
                  <input
                    required
                    value={profile.utc_offset}
                    onChange={(e) => setting("utc_offset", e.target.value)}
                  />
                </label>
              </div>
              {profile.sensor_time && (
                <button
                  className="pilot-link"
                  type="button"
                  disabled={Boolean(profile.sensor_date && !profile.sensor_date_order)}
                  onClick={() => void useSampleWindow()}
                >
                  采用文件首末采样时间
                </button>
              )}
              <label>
                交班记录
                <textarea
                  rows={3}
                  value={incident.handover}
                  onChange={(e) => field("handover", e.target.value)}
                />
              </label>
              <ReferenceInput draft={reference} profile={profile} onChange={setReference} rehearsal={dataSource === "rehearsal"}/>
              <details>
                <summary>附上 SOP 和已有维修资料</summary>
                <label>
                  SOP 原文
                  <textarea
                    value={incident.sop}
                    onChange={(e) => field("sop", e.target.value)}
                  />
                </label>
                <label>
                  已有维修资料
                  <textarea
                    value={incident.maintenance}
                    onChange={(e) => field("maintenance", e.target.value)}
                  />
                </label>
              </details>
            </>
          )}
          {step === 3 && preview && (
            <>
              <h3>{incident.title}</h3>
              <p>{dataSource === "rehearsal" ? "演练数据 · 维修结果归入演示案例" : "现场数据 · 维修结果归入试点案例"}</p>
              <p>
                {profile.line} · {profile.station} · {profile.recipe}
              </p>
              {Object.values(profile.points).some(p => !hasRecipeLimits(p)) && (
                <p>仅观察趋势的点位：{Object.entries(profile.points).filter(([, p]) => !hasRecipeLimits(p)).map(([k]) => FIELD_LABEL[k]).join("、")}</p>
              )}
              <p>
                时间窗内有 {preview.sensor_count} / {preview.sensor_total}{" "}
                条采样{preview.alarm_source_available === false ? "。报警原件未提供。" : `和 ${preview.alarm_count} / ${preview.alarm_total} 条报警。`}
              </p>
              <p>
                UTC 时间窗：{preview.window.start} 至 {preview.window.end}
              </p>
              {!!preview.unknown_codes.length && (
                <p className="pilot-warning">
                  未映射的报警码将保留原文：{preview.unknown_codes.join("、")}
                </p>
              )}
              {!!preview.missing_fields.length && (
                <p className="pilot-warning">
                  窗口内缺少有效读数：
                  {preview.missing_fields.map((k) => FIELD_LABEL[k]).join("、")}
                </p>
              )}
              {preview.reference_comparison && <ReferenceReview comparison={preview.reference_comparison} offset={profile.utc_offset}/>}
              {preview.material_trace && <MaterialReview trace={preview.material_trace} offset={profile.utc_offset}/>}
              <h3>点位换算抽样</h3>
              <div className="pilot-table">
                <table>
                  <thead>
                    <tr>
                      <th>UTC 采样时间</th>
                      {Object.keys(profile.points).map((k) => (
                        <th key={k}>
                          {FIELD_LABEL[k]} ({config?.fields[k].units[0]})
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {preview.sensor_preview.map((r) => (
                      <tr key={r.timestamp}>
                        <td>{r.timestamp}</td>
                        {Object.keys(profile.points).map((k) => (
                          <td key={k}>{r[k] || "缺失"}</td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {preview.alarm_preview.length > 0 && (
                <p>
                  标准化报警抽样：
                  {preview.alarm_preview.map((r) => r.alarm_code).join("、")}
                </p>
              )}
            </>
          )}
        </fieldset>
        {error && <ErrorBanner message={error} />}
        <footer>
          {step > 1 && (
            <button
              className="icon-command"
              type="button"
              disabled={busy}
              onClick={() => {
                setError("");
                setStep(step - 1);
              }}
            >
              上一步
            </button>
          )}
          <button
            className="icon-command pilot-primary"
            disabled={
              busy ||
              (step === 1 && (!sources.sensor_csv || (!alarmUnavailable && !sources.alarm_csv)))
            }
          >
            {busy
              ? "处理中…"
              : step === 1
                ? "读取表头"
                : step === 2
                  ? "预览映射结果"
                  : "保存映射并导入案例"}
          </button>
        </footer>
      </form>
    </section>
  );
}
