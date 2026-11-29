import { plantTime } from "../lib/plantTime";
import { Activity, ChevronLeft, ChevronRight } from "lucide-react";
import { useEffect, useState } from "react";
import { AuthenticationRequired, pilotRequest } from "../lib/api";
import { FIELD_LABEL, hasRecipeLimits, type Profile } from "../lib/pilot";
import type { Evidence } from "../types";
import { ErrorBanner, Loading } from "./Feedback";
import { Section } from "./Section";
import "./SignalTrace.css";

type Source = { timestamp: string; source_time: string | null; row: number };
type Reading = Source & {
  kind: "sensor";
  gap_before_seconds?: number;
  raw: Record<string, string>;
  values: Record<string, number | null>;
};
type Alarm = Source & {
  kind: "alarm";
  code: string;
  raw_code: string;
  severity: string;
  message: string;
  status: string;
};
type Observation = Reading | Alarm;
type Trace = {
  page: number;
  pages: number;
  start: string;
  end: string;
  records: Observation[];
  units: Record<string, string>;
  sensor_file: string;
  alarm_file: string | null;
  sensor_count: number;
  sampling_period_seconds?: number | null;
  alarm_count: number | null;
  alarm_source_available?: boolean;
};

function matchesEvidence(record: Observation, evidence: Evidence) {
  const row = Number(evidence.source_ref?.match(/^CSV 行 (\d+)/)?.[1]);
  return (
    record.timestamp === evidence.timestamp &&
    record.kind === (evidence.field ? "sensor" : "alarm") &&
    (!row || record.row === row)
  );
}

function microsecondRemainder(timestamp: string) {
  const fraction = timestamp.match(/\.([0-9]+)/)?.[1] || "";
  return Number(fraction.slice(3, 6).padEnd(3, "0"));
}

function Lane({
  field,
  profile,
  data,
  selected,
  onSelect,
}: {
  field: string;
  profile: Profile;
  data: Trace;
  selected: number;
  onSelect: (index: number) => void;
}) {
  const point = profile.points[field];
  const unit = data.units[field];
  const samples = data.records.filter((r): r is Reading => r.kind === "sensor");
  const values = samples
    .map((s) => s.values[field])
    .filter((v): v is number => v != null);
  const limits = hasRecipeLimits(point) ? point : null;
  const outside = limits ? values.filter(v => v < limits.low || v > limits.high).length : 0;
  const extent = limits ? [...values, limits.low, limits.high] : values;
  const low = extent.length ? Math.min(...extent) : 0,
    high = extent.length ? Math.max(...extent) : 0;
  const start = Date.parse(data.start),
    startRemainder = microsecondRemainder(data.start);
  const elapsed = (time: string) =>
    (Date.parse(time) - start) * 1000 +
    microsecondRemainder(time) -
    startRemainder;
  const duration = elapsed(data.end);
  const x = (time: string) =>
    duration > 0 ? (1000 * elapsed(time)) / duration : 500;
  // Divide before subtracting for valid large values that span both signs.
  const scale = Math.max(Math.abs(high), Math.abs(low), 1);
  const y = (value: number) =>
    high === low ? 52 : 94 -
    84 * ((value / scale - low / scale) / (high / scale - low / scale));
  let segmentOpen = false;
  let path = "";
  const dots = [];
  for (const sample of samples) {
    const value = sample.values[field];
    if (value == null) {
      segmentOpen = false;
      continue;
    }
    const px = x(sample.timestamp),
      py = y(value);
    const connect = segmentOpen && sample.gap_before_seconds === undefined && data.sampling_period_seconds !== null;
    path += (connect ? " L" : " M") + px + " " + py;
    segmentOpen = true;
    dots.push(
      <path
        key={sample.row}
        d={`M ${px} ${py} h 0.001`}
        className={
          limits && (value < limits.low || value > limits.high) ? "trace-exceed" : "trace-dot"
        }
      />,
    );
  }
  const alarms = data.records.filter((r): r is Alarm => r.kind === "alarm");
  const mark = data.records[selected];
  return (
    <figure className="trace-lane">
      <figcaption>
        <strong>
          {FIELD_LABEL[field]} <small>({unit})</small>
        </strong>
        <span>
          {limits ? `配方范围 ${limits.low}–${limits.high} ${unit}` : "仅观察趋势 · 配方限值未提供"}
        </span>
        {outside > 0 && <span>越限 {outside} 次</span>}
        {values.length < samples.length && (
          <span>缺测 {samples.length - values.length} 次</span>
        )}
      </figcaption>
      <div className="trace-viewport">
        <div className="trace-scale" aria-hidden="true">
          <span>{extent.length ? high : "—"}</span>
          <span>{extent.length && high !== low ? low : ""}</span>
        </div>
        <svg
          role="img"
          aria-label={
            FIELD_LABEL[field] +
            "与报警时间对照，" +
            values.length +
            " 个有效读数"
          }
          viewBox="-3 0 1006 104"
          preserveAspectRatio="none"
          onClick={(e) => {
            const bounds = e.currentTarget.getBoundingClientRect();
            const target =
              ((e.clientX - bounds.left) / bounds.width) * 1006 - 3;
            let closest = 0;
            for (let i = 1; i < data.records.length; i++)
              if (
                Math.abs(x(data.records[i].timestamp) - target) <
                Math.abs(x(data.records[closest].timestamp) - target)
              )
                closest = i;
            onSelect(closest);
          }}
        >
          {limits && <rect
            className="trace-band"
            x="0"
            width="1000"
            y={y(limits.high)}
            height={y(limits.low) - y(limits.high)}
          />}
          {limits && [limits.low, limits.high].map((limit) => (
            <line
              key={limit}
              className="trace-limit"
              x1={0}
              x2={1000}
              y1={y(limit)}
              y2={y(limit)}
            />
          ))}
          {Array.from(new Set(alarms.map((a) => a.timestamp))).map((t) => (
            <line
              key={t}
              className="trace-alarm"
              x1={x(t)}
              x2={x(t)}
              y1="2"
              y2="101"
            />
          ))}
          <path className="trace-line" d={path} />
          {dots}
          {mark && (
            <line
              className="trace-cursor"
              x1={x(mark.timestamp)}
              x2={x(mark.timestamp)}
              y1="0"
              y2="104"
            />
          )}
        </svg>
      </div>
      {values.length === 0 && (
        <p className="trace-note">本段没有该点位的有效读数。</p>
      )}
    </figure>
  );
}

export function SignalTrace({
  caseId,
  apiKey,
  profile,
  evidence,
  onUnauthorized,
}: {
  caseId: string;
  apiKey: string;
  profile: Profile;
  evidence: Evidence[];
  onUnauthorized: () => void;
}) {
  const fields = Object.keys(profile.points);
  const first =
    evidence.find((e) => e.field && fields.includes(e.field))?.field ||
    fields[0];
  const [field, setField] = useState(first);
  const [comparison, setComparison] = useState("");
  const [request, setRequest] = useState<{ page: number; anchor?: Evidence }>({
    page: 1,
  });
  const [data, setData] = useState<Trace | null>(null);
  const [selected, setSelected] = useState(0);
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    setError("");
    setData(null);
    const anchor = request.anchor;
    const params = new URLSearchParams({ page: String(request.page) });
    if (anchor?.timestamp) {
      params.set("at", anchor.timestamp);
      const row = anchor.source_ref?.match(/^CSV 行 (\d+)/)?.[1];
      if (!anchor.field && row) params.set("alarm_row", row);
    }
    pilotRequest<Trace>(
      "/cases/" + encodeURIComponent(caseId) + "/signals?" + params,
      { apiKey, signal: controller.signal },
    )
      .then((result) => {
        if (controller.signal.aborted) return;
        const index = anchor
          ? result.records.findIndex((r) => matchesEvidence(r, anchor))
          : 0;
        setSelected(Math.max(0, index));
        setData(result);
      })
      .catch((err) => {
        if (controller.signal.aborted) return;
        if (err instanceof AuthenticationRequired) onUnauthorized();
        else setError(err instanceof Error ? err.message : "无法读取采样");
      });
    return () => controller.abort();
  }, [caseId, apiKey, onUnauthorized, request]);
  const item = data?.records[selected];
  const gaps = data?.records.flatMap(record =>
    record.kind === "sensor" && record.gap_before_seconds !== undefined ? [record.gap_before_seconds] : []) ?? [];
  const lanes =
    comparison && comparison !== field ? [field, comparison] : [field];
  const anchors = evidence.filter((ev) => ev.timestamp && ev.source_ref);
  return (
    <Section title="采样趋势与报警" icon={<Activity size={17} />}>
      <div className="signal-trace">
        <div className="trace-controls">
          <label>
            主点位
            <select
              value={field}
              onChange={(e) => {
                setField(e.target.value);
                if (e.target.value === comparison) setComparison(field);
              }}
            >
              {fields.map((f) => (
                <option key={f} value={f}>
                  {FIELD_LABEL[f]}
                </option>
              ))}
            </select>
          </label>
          {fields.length > 1 && (
            <label>
              对照点位
              <select
                value={comparison}
                onChange={(e) => setComparison(e.target.value)}
              >
                <option value="">选择点位</option>
                {fields
                  .filter((f) => f !== field)
                  .map((f) => (
                    <option key={f} value={f}>
                      {FIELD_LABEL[f]}
                    </option>
                  ))}
              </select>
            </label>
          )}
          {anchors.length > 0 && (
            <label>
              定位诊断证据
              <select
                value={
                  request.anchor &&
                  item &&
                  matchesEvidence(item, request.anchor)
                    ? request.anchor.id
                    : ""
                }
                onChange={(e) => {
                  const ev = anchors.find((v) => v.id === e.target.value);
                  if (ev?.field && fields.includes(ev.field)) {
                    setField(ev.field);
                    if (comparison === ev.field) setComparison("");
                  }
                  setRequest({ page: data?.page || 1, anchor: ev });
                }}
              >
                <option value="">选择证据</option>
                {anchors.map((ev) => (
                  <option key={ev.id} value={ev.id}>
                    {ev.id} · {ev.field ? FIELD_LABEL[ev.field] : ev.value} ·{" "}
                    {ev.source_ref?.split(" · ")[0]}
                  </option>
                ))}
              </select>
            </label>
          )}
        </div>
        {error ? (
          <ErrorBanner
            message={error}
            onRetry={() => setRequest({ ...request })}
          />
        ) : !data ? (
          <Loading label="正在读取原始采样" />
        ) : (
          <>
            <p className="trace-summary">
              事故窗口共 {data.sensor_count} 条采样 · {data.alarm_source_available === false ? "报警原件未提供" : `${data.alarm_count} 条报警`} ·
              产线时间 UTC{profile.utc_offset}
            </p>
            {data.sampling_period_seconds === null && data.sensor_count > 1 && (
              <p className="trace-note">采样周期无法确定，仅显示实测点。</p>
            )}
            {gaps.length > 0 && (
              <p className="trace-note">典型采样间隔 {data.sampling_period_seconds} 秒。本页有 {gaps.length} 处采样断档，最长 {Math.max(...gaps)} 秒。</p>
            )}
            <div className="trace-key">
              {lanes.some(f => hasRecipeLimits(profile.points[f])) && <span className="trace-key-band">配方范围</span>}
              <span className="trace-key-signal">采样</span>
              {data.alarm_source_available !== false && <span className="trace-key-alarm">报警时刻</span>}
              <span className="trace-key-cursor">选中时刻</span>
            </div>
            {lanes.map((f) => (
              <Lane
                key={f}
                field={f}
                profile={profile}
                data={data}
                onSelect={setSelected}
                selected={selected}
              />
            ))}
            <div className="trace-times">
              <time>{plantTime(data.start, profile.utc_offset)}</time>
              <time>{plantTime(data.end, profile.utc_offset)}</time>
            </div>
            {data.pages > 1 && (
              <nav className="trace-pages" aria-label="趋势分页">
                <button
                  className="icon-command"
                  disabled={data.page === 1}
                  onClick={() => setRequest({ page: data.page - 1 })}
                >
                  上一段
                </button>
                <span>
                  第 {data.page} / {data.pages} 段
                </span>
                <button
                  className="icon-command"
                  disabled={data.page === data.pages}
                  onClick={() => setRequest({ page: data.page + 1 })}
                >
                  下一段
                </button>
              </nav>
            )}
            {item && (
              <div className="trace-readout">
                <label>
                  核对原始记录
                  <select
                    value={selected}
                    onChange={(e) => setSelected(Number(e.target.value))}
                  >
                    {data.records.map((record, i) => (
                      <option key={i} value={i}>
                        {plantTime(record.timestamp, profile.utc_offset)} ·{" "}
                        {record.kind === "alarm"
                          ? "报警 " + record.code
                          : "采样"}{" "}
                        · 行 {record.row}
                      </option>
                    ))}
                  </select>
                </label>
                <div className="trace-step">
                  <button
                    className="icon-command"
                    aria-label="上一条原始记录"
                    disabled={selected === 0}
                    onClick={() => setSelected(selected - 1)}
                  >
                    <ChevronLeft size={16} />
                  </button>
                  <button
                    className="icon-command"
                    aria-label="下一条原始记录"
                    disabled={selected === data.records.length - 1}
                    onClick={() => setSelected(selected + 1)}
                  >
                    <ChevronRight size={16} />
                  </button>
                </div>
                <div className="trace-source" aria-live="polite">
                  <strong>
                    {item.kind === "alarm" ? data.alarm_file : data.sensor_file}{" "}
                    · CSV 行 {item.row}
                  </strong>
                  {item.source_time && <p>原始时间 {item.source_time}</p>}
                  {item.kind === "sensor" && item.gap_before_seconds !== undefined &&
                    <p>距上一条采样 {item.gap_before_seconds} 秒。</p>}
                  {item.kind === "sensor" ? (
                    lanes.map((f) => (
                      <p key={f}>
                        {profile.points[f].column}{" "}
                        <b>
                          {item.values[f] == null
                            ? "缺测"
                            : item.raw[f] + " " + profile.points[f].unit}
                        </b>
                        {item.values[f] != null &&
                          profile.points[f].unit !== data.units[f] && (
                            <>
                              {" "}
                              → {item.values[f]} {data.units[f]}
                            </>
                          )}
                      </p>
                    ))
                  ) : (
                    <p>
                      {item.raw_code === item.code
                        ? item.code
                        : item.raw_code + " → " + item.code}{" "}
                      {[item.status, item.message].filter(Boolean).join(" · ")}
                    </p>
                  )}
                </div>
              </div>
            )}
          </>
        )}
      </div>
    </Section>
  );
}
