import { useState } from "react";
import { AuthenticationRequired, pilotRequest } from "../lib/api";
import { ALARM_LABEL, FIELD_LABEL, hasRecipeLimits, type Profile } from "../lib/pilot";
import { ErrorBanner } from "./Feedback";

export function MappingSnapshot({
  profile,
  apiKey,
  caseId,
  onUnauthorized,
}: {
  profile: Profile;
  apiKey: string;
  caseId: string;
  onUnauthorized: () => void;
}) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function download() {
    setBusy(true);
    setError("");
    try {
      const raw = await pilotRequest(
        "/cases/" + encodeURIComponent(caseId) + "/source",
        { apiKey },
      );
      const url = URL.createObjectURL(
        new Blob([JSON.stringify(raw, null, 2)], { type: "application/json" }),
      );
      const a = document.createElement("a");
      a.href = url;
      a.download = caseId + "-source.json";
      document.body.append(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (err) {
      if (err instanceof AuthenticationRequired) onUnauthorized();
      else setError(err instanceof Error ? err.message : "读取原件失败");
    } finally {
      setBusy(false);
    }
  }
  return (
    <details className="mapping-snapshot">
      <summary>本次导入映射 · {profile.recipe}</summary>
      <p>
        {profile.line} · {profile.station} · UTC{profile.utc_offset}
      </p>
      <dl className="repair-fields">
        {Object.entries(profile.points).map(([k, p]) => (
          <div key={k}>
            <dt>{FIELD_LABEL[k]}</dt>
            <dd>
              {p.column} ({p.unit}) · {hasRecipeLimits(p) ? `标准单位范围 ${p.low}–${p.high}` : "仅观察趋势 · 配方限值未提供"}
              {p.critical ? " · 关键点位" : ""}
            </dd>
          </div>
        ))}
      </dl>
      <p>采样时间列：{profile.sensor_time}</p>
      {profile.sensor_date && <p>采样日期列：{profile.sensor_date}（{profile.sensor_date_order}）</p>}
      {Object.values(profile.alarm_columns).some(Boolean) && <p>
        报警列：
        {Object.entries(profile.alarm_columns)
          .filter(([, col]) => col)
          .map(([key, col]) => ALARM_LABEL[key] + "＝" + col)
          .join("、")}
      </p>}
      {Object.keys(profile.alarm_codes).length > 0 && (
        <p>
          报警码映射：
          {Object.entries(profile.alarm_codes)
            .map(([raw, code]) => raw + " → " + code)
            .join("、")}
        </p>
      )}
      <button className="pilot-link" onClick={download} disabled={busy}>
        下载原始数据与映射
      </button>
      {error && <ErrorBanner message={error} />}
    </details>
  );
}
