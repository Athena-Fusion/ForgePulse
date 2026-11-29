import type { Dispatch, SetStateAction } from "react";
import { plantTime } from "../lib/plantTime";
import { ChartNoAxesCombined } from "lucide-react";
import {
  FIELD_LABEL,
  type ObservedValues,
  type Profile,
  type ReferenceComparison,
  type ReferenceKind,
} from "../lib/pilot";
import { RawFile } from "./RawFile";
import { Section } from "./Section";
import "./ReferenceRun.css";

const KIND = { steady: "稳定生产", normal_changeover: "正常换卷" };

export interface ReferenceDraft {
  file: string;
  csv: string;
  source: string;
  reviewer: string;
  kind: ReferenceKind | "";
  line: string;
  station: string;
  recipe: string;
  confirmed: boolean;
}

const SOURCE_FIELDS = [
  ["line", "参考产线"],
  ["station", "参考工位"],
  ["recipe", "参考配方"],
  ["source", "参考来源记录"],
  ["reviewer", "参考审核人"],
] as const;

const EXAMPLE: ReferenceDraft = {
  file: "演练参考采样.csv",
  csv: [
    "时间,二区温度,卷材张力,产线,工位,配方",
    "2026-01-12 07:40,89,119,演练线,干燥二区,演练配方",
    "2026-01-12 07:42,90,,演练线,干燥二区,演练配方",
    "2026-01-12 07:44,91,121,演练线,干燥二区,演练配方",
    "2026-01-12 07:46,90,120,演练线,干燥二区,演练配方",
  ].join("\n"),
  kind: "steady",
  source: "演练记录 REF-01",
  reviewer: "演练审核员",
  line: "演练线",
  station: "干燥二区",
  recipe: "演练配方",
  confirmed: false,
};

export function ReferenceInput({
  draft,
  onChange,
  profile,
  rehearsal,
}: {
  draft: ReferenceDraft | null;
  onChange: Dispatch<SetStateAction<ReferenceDraft | null>>;
  profile: Profile;
  rehearsal: boolean;
}) {
  function enable() {
    onChange({
      file: "历史参考.csv",
      csv: "",
      source: "",
      reviewer: "",
      kind: "",
      line: profile.line,
      station: profile.station,
      recipe: profile.recipe,
      confirmed: false,
    });
  }
  return (
    <details className="roll-import">
      <summary>附上同配方历史参考段（可选）{draft && " · 已启用"}</summary>
      <p>
        从事故前选一段已核验的稳定生产或正常换卷记录。整份参考 CSV
        使用本案的采样时间列、点位、单位和时区。每个点位至少需三个不同时刻的有效读数才能比较。
      </p>
      {!draft ? (
        <div className="reference-buttons">
          <button type="button" className="pilot-link" onClick={enable}>
            添加参考段
          </button>
          {rehearsal && (
            <button
              type="button"
              className="pilot-link"
              onClick={() => onChange({ ...EXAMPLE })}
            >
              填入演练参考段
            </button>
          )}
        </div>
      ) : (
        <>
          <div className="pilot-grid compact">
            {SOURCE_FIELDS.map(([key, label]) => (
              <label key={key}>
                {label}
                <input
                  required
                  value={draft[key]}
                  maxLength={180}
                  placeholder={
                    key === "source"
                      ? "如 historian 导出单或批记录编号"
                      : undefined
                  }
                  onChange={(e) =>
                    onChange({
                      ...draft,
                      [key]: e.target.value,
                      confirmed: false,
                    })
                  }
                />
              </label>
            ))}
            <label>
              参考工况
              <select
                required
                value={draft.kind}
                onChange={(e) =>
                  onChange({
                    ...draft,
                    kind: e.target.value as ReferenceDraft["kind"],
                    confirmed: false,
                  })
                }
              >
                <option value="">选择已核验的工况</option>
                {Object.entries(KIND).map(([value, text]) => (
                  <option key={value} value={value}>
                    {text}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <RawFile
            label="历史参考"
            value={draft.csv}
            onChange={(csv, file) =>
              onChange((current) => current && ({
                ...current, csv, file: file || current.file, confirmed: false,
              }))
            }
          />
          <label className="pilot-check">
            <input
              type="checkbox"
              required
              checked={draft.confirmed}
              onChange={(e) =>
                onChange({ ...draft, confirmed: e.target.checked })
              }
            />
            已核对参考来源、工况、归属及采样单位
          </label>
          <button
            type="button"
            className="pilot-link"
            onClick={() => onChange(null)}
          >
            移除本次参考段
          </button>
        </>
      )}
    </details>
  );
}

const format = new Intl.NumberFormat("zh-CN", { maximumSignificantDigits: 10 });
function range(sample: ObservedValues) {
  if (sample.low === null || sample.high === null || sample.median === null)
    return "无有效读数";
  return (
    format.format(sample.low) +
    " 至 " +
    format.format(sample.high) +
    " · 中位 " +
    format.format(sample.median)
  );
}

export function ReferenceReview({
  comparison: c,
  offset,
}: {
  comparison: ReferenceComparison;
  offset: string;
}) {
  return (
    <Section
      title="同配方历史参考段"
      icon={<ChartNoAxesCombined size={16} />}
      className="run-reference"
    >
      <p>
        <strong>{KIND[c.kind]}</strong> · {c.line} / {c.station} / {c.recipe}
      </p>
      <p>
        {c.source} · {c.file} · 审核人 {c.reviewer}
      </p>
      <p>
        参考段 {plantTime(c.first, offset)} 至{" "}
        {plantTime(c.last, offset)}（UTC{offset}），共 {c.rows} 条采样，最大相邻间隔{" "}
        {format.format(c.largest_sample_gap_seconds)} 秒。
      </p>
      <ul>
        {c.points.map((p) => (
          <li key={p.field}>
            <strong>
              {FIELD_LABEL[p.field] || p.field}（{p.unit}）
            </strong>
            <span>原始列 {p.column}</span>
            <dl>
              <dt>参考样本</dt>
              <dd>
                {p.reference_column_present
                  ? range(p.reference)
                  : "文件缺少此列"}{" "}
                · 有效 {p.reference.valid}，缺 {p.reference.missing}
              </dd>
              <dt>事故样本</dt>
              <dd>
                {range(p.incident)} · 有效 {p.incident.valid}，缺{" "}
                {p.incident.missing}
              </dd>
              <dt>超出参考范围</dt>
              <dd>
                {p.outside === null
                  ? "有效读数不足，无法比较"
                  : p.outside + " / " + p.incident.valid + " 条有效事故读数"}
              </dd>
            </dl>
          </li>
        ))}
      </ul>
      <p>
        范围取该段实测最小值与最大值，分母取有效事故读数。空白采样保留为缺测。工艺控制限与诊断评分独立计算。
      </p>
    </Section>
  );
}
