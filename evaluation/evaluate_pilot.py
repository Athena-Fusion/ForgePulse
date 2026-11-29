#!/usr/bin/env python3
"""Freeze pilot predictions and evaluate a separately completed, blinded review sheet."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import sqlite3
import sys
from collections import defaultdict
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app" / "backend"))

from forgepulse_api.services.rehearsal import known_rehearsal
from forgepulse_api.services.diagnosis import DiagnosisAgent, _load_fault_modes
from forgepulse_api.services.plant_csv import source_table_digest, timestamp

COLUMNS = ("cohort_id", "case_id", "reviewer", "reference_mode", "expert_evidence",
           "manual_minutes", "assisted_minutes")
UNCERTAIN = {"insufficient_evidence", "conflicting_evidence"}
STATUSES = UNCERTAIN | {"confirmed", "provisional"}
LABELS = {"sufficient", *UNCERTAIN}
REVIEW_FLAGS = {
    "wrong_primary": "首位候选与独立结论不同",
    "no_primary": "已确认库内根因，系统无首位候选",
    "outside_overcalled": "库外根因，系统给出确定或初步诊断",
    "evidence_overcalled": "专家认为证据不足或冲突，系统给出确定或初步诊断",
    "different_caution": "系统与专家标记的证据问题不同",
    "cautious_on_sufficient": "专家认为证据充分，系统仍提示不足或冲突",
}


def cohort_digest(snapshot: dict) -> str:
    body = {k: v for k, v in snapshot.items() if k != "cohort_id"}
    data = json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(data.encode()).hexdigest()


def _incident_identity(manifest: dict, raw: dict) -> tuple:
    profile = raw.get("profile") or {}
    window = manifest.get("incident_window") or {}
    line = manifest.get("line") or profile.get("line")
    station = manifest.get("station") or profile.get("station")
    start, end = (window.get(key) or raw.get(key) for key in ("start", "end"))
    alarm = raw.get("alarm_csv")
    missing_alarm = manifest.get("alarm_source_available") is False
    if missing_alarm and alarm is not None:
        raise ValueError("报警来源标记与原件不符")
    if (not all(isinstance(v, str) and v.strip() for v in (line, station, start, end, raw.get("sensor_csv")))
            or (not missing_alarm and not (isinstance(alarm, str) and alarm.strip()))):
        raise ValueError("缺少原始点表、报警表或事故范围，无法核对是否重复")
    offset = profile.get("utc_offset", "+08:00")
    return (line.strip(), station.strip(), timestamp(start, offset), timestamp(end, offset),
            source_table_digest(raw["sensor_csv"], "传感器"),
            None if missing_alarm else source_table_digest(alarm, "报警"))


def freeze(db_path: Path, case_ids: list[str], output: Path) -> None:
    if not case_ids or len(set(case_ids)) != len(case_ids):
        raise ValueError("请选择至少一个案例，每个案例只指定一次")
    if output.exists():
        raise ValueError(f"输出目录已存在，请为本轮盲评选一个新目录：{output}")
    cases = {}
    incidents_seen = {}
    # Read only the immutable input snapshots, under one database snapshot.
    with closing(sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        has_rehearsals = db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='rehearsal_cases'"
        ).fetchone()
        for case_id in case_ids:
            if has_rehearsals and db.execute(
                "SELECT 1 FROM rehearsal_cases WHERE case_id=?", (case_id,)
            ).fetchone():
                raise ValueError(f"演练案例不可进入现场盲评：{case_id}")
            row = db.execute("SELECT normalized, raw FROM incidents WHERE id=?", (case_id,)).fetchone()
            if row is None:
                raise ValueError(f"试点库中没有导入案例 {case_id}")
            raw = json.loads(row[1])
            data = json.loads(row[0])
            if raw.get("data_source") == "rehearsal" or data["manifest"].get("data_source") == "rehearsal":
                raise ValueError(f"演练案例不可进入现场盲评：{case_id}")
            if known_rehearsal(raw.get("sensor_csv"), raw.get("alarm_csv")):
                raise ValueError(f"原始 CSV 属于内置演练，无法进入现场盲评：{case_id}")
            try:
                identity = _incident_identity(data["manifest"], raw)
            except ValueError as exc:
                raise ValueError(f"无法核验盲评案例 {case_id}：{exc}") from exc
            # Within a matching sensor export and window an absent alarm attachment
            # cannot establish a second incident, regardless of selection order.
            alarms_seen = incidents_seen.setdefault(identity[:-1], {})
            alarm_digest = identity[-1]
            previous = next(iter(alarms_seen.values()), None) if alarm_digest is None else (
                alarms_seen.get(None) or alarms_seen.get(alarm_digest))
            if previous:
                raise ValueError(f"重复事故：{previous} 与 {case_id} 的产线、工位、时间窗和传感器原表相同，报警原件相同或未提供。请只选一个版本")
            alarms_seen[alarm_digest] = case_id
            diagnosis = DiagnosisAgent(case_id, data, reasoning="off").run()
            primary = diagnosis.primary_root_cause
            cases[case_id] = {
                "primary_mode": primary.fault_mode_id if primary else None,
                "status": diagnosis.diagnosis_status,
                "input_sha256": hashlib.sha256(row[0].encode()).hexdigest(),
            }
    snapshot = {"format": 1, "frozen_at": datetime.now(timezone.utc).isoformat(),
                "mode_ids": [mode["fault_mode_id"] for mode in _load_fault_modes()], "cases": cases}
    cohort = snapshot["cohort_id"] = cohort_digest(snapshot)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as staging:
        stage = Path(staging) / "review"
        stage.mkdir(mode=0o700)
        (stage / "predictions.private.json").write_text(
            json.dumps(snapshot, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8",
        )
        with (stage / "blind.csv").open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=COLUMNS)
            writer.writeheader()
            writer.writerows({"cohort_id": cohort, "case_id": case_id} for case_id in cases)
        stage.rename(output)


def read_labels(path: Path, cohort: str, cases: dict):
    rows = defaultdict(list)
    ignored = []
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle, strict=True)
        fields = reader.fieldnames or []
        if not set(COLUMNS).issubset(fields) or len(fields) != len(set(fields)):
            raise ValueError("盲评 CSV 缺少必需字段或有重复表头")
        for row in reader:
            if None in row:
                raise ValueError(f"CSV 第 {reader.line_num} 行列数超过表头")
            row = {key: (row.get(key) or "").strip() for key in COLUMNS}
            if not any(row.values()):
                continue
            if row["cohort_id"] != cohort:
                raise ValueError(f"CSV 第 {reader.line_num} 行不属于本轮冻结批次")
            case = row["case_id"]
            if case not in cases:
                ignored.append({"row": reader.line_num, "case_id": case, "reason": "outside_cohort"})
            else:
                rows[case].append(row)
    return rows, ignored


def ratio(hits: int, total: int):
    return {"numerator": hits, "denominator": total}


def _positive_minutes(value):
    try:
        minutes = float(value)
        return minutes if math.isfinite(minutes) and minutes > 0 else None
    except (ValueError, TypeError):
        return None


def evaluate(frozen_path: Path, csv_path: Path) -> dict:
    snapshot = json.loads(frozen_path.read_text(encoding="utf-8"))
    if snapshot.get("cohort_id") != cohort_digest(snapshot):
        raise ValueError("冻结摘要不符，预测文件已变更")
    cases = snapshot.get("cases")
    mode_ids = set(snapshot["mode_ids"])
    if snapshot.get("format") != 1 or not isinstance(cases, dict) or not cases or not mode_ids:
        raise ValueError("冻结文件缺少批次或故障模式")
    for case_id, pred in cases.items():
        if pred["status"] not in STATUSES or (pred["primary_mode"] is not None and pred["primary_mode"] not in mode_ids):
            raise ValueError(f"冻结文件包含无效预测：{case_id}")
    rows, ignored = read_labels(csv_path, snapshot["cohort_id"], cases)
    excluded, time_excluded, time_pairs = {}, {}, {}
    case_reviews = {}
    known = top_hits = outside = outside_cautious = pending = 0
    by_evidence = {state: dict(total=0, exact=0, cautious=0, overcalled=0, confirmed=0)
                   for state in sorted(UNCERTAIN)}
    for case_id, pred in cases.items():
        candidates = rows.get(case_id, [])
        if len(candidates) != 1:
            excluded[case_id] = "missing_row" if not candidates else "duplicate_rows"
            continue
        row = candidates[0]
        mode = row["reference_mode"].upper()
        evidence = row["expert_evidence"].lower()
        if not row["reviewer"] or not mode or not evidence:
            excluded[case_id] = "incomplete_review"
            continue
        if mode not in mode_ids | {"OUTSIDE", "PENDING"} or evidence not in LABELS:
            excluded[case_id] = "invalid_label"
            continue
        cautious = pred["status"] in UNCERTAIN
        flags = []
        if mode in mode_ids:
            known += 1
            top_hits += int(mode == pred["primary_mode"])
            if pred["primary_mode"] != mode:
                flags.append("wrong_primary" if pred["primary_mode"] else "no_primary")
        elif mode == "OUTSIDE":
            outside += 1
            outside_cautious += int(cautious)
            if not cautious:
                flags.append("outside_overcalled")
        else:
            pending += 1
        if evidence in UNCERTAIN:
            item = by_evidence[evidence]
            item["total"] += 1
            item["exact"] += int(pred["status"] == evidence)
            item["cautious"] += int(cautious)
            item["overcalled"] += int(not cautious)
            item["confirmed"] += int(pred["status"] == "confirmed")
            if pred["status"] != evidence:
                flags.append("different_caution" if cautious else "evidence_overcalled")
        elif cautious:
            flags.append("cautious_on_sufficient")
        case_reviews[case_id] = {"reference_mode": mode, "primary_mode": pred["primary_mode"],
                                 "expert_evidence": evidence, "predicted_status": pred["status"], "flags": flags}
        before, after = (_positive_minutes(row[col]) for col in ("manual_minutes", "assisted_minutes"))
        if before is None or after is None:
            time_excluded[case_id] = "missing_or_invalid_pair"
        else:
            time_pairs[case_id] = {"manual_minutes": before, "assisted_minutes": after,
                                   "minutes_saved": before - after}

    savings = sorted(pair["minutes_saved"] for pair in time_pairs.values())
    n = len(savings)
    faster = sum(value > 0 for value in savings)
    slower = sum(value < 0 for value in savings)
    median = None
    if n:
        # Half-sum avoids overflow when averaging two very large finite differences.
        median = savings[n // 2] if n % 2 else savings[n // 2 - 1] / 2 + savings[n // 2] / 2
    incomplete = sum(reason in {"missing_row", "incomplete_review"} for reason in excluded.values())
    return {
        "cohort_id": snapshot["cohort_id"], "frozen_at": snapshot["frozen_at"],
        "selected": len(cases), "reviewed": len(cases) - len(excluded), "incomplete": incomplete, "invalid": len(excluded) - incomplete,
        "pending_cause": pending, "known_cause": known, "outside_cause": outside,
        "known_mode_coverage": ratio(known, known + outside),
        "top1_known": ratio(top_hits, known), "top1_all_resolved": ratio(top_hits, known + outside),
        "outside_cautious": ratio(outside_cautious, outside),
        "outside_overcalled": ratio(outside - outside_cautious, outside),
        "evidence": by_evidence, "case_reviews": case_reviews,
        "time": {"paired": n, "median_minutes_saved": median, "excluded_from_selected": len(cases) - n,
                 "faster": faster, "unchanged": n - faster - slower, "slower": slower, "pairs": time_pairs},
        "excluded_reviews": excluded, "excluded_time_pairs_for_reviewed": time_excluded, "ignored_rows": ignored,
    }


def display(result: dict):
    def fraction(key):
        metric = result[key]
        return f"{metric['numerator']}/{metric['denominator']}" if metric["denominator"] else "无可评样本（0/0）"
    print(f"选取 {result['selected']} 宗，完成盲评 {result['reviewed']} 宗，未完成 {result['incomplete']} 宗，无效 {result['invalid']} 宗，已评但根因待查 {result['pending_cause']} 宗。")
    print(f"首位命中（库内） {fraction('top1_known')}；首位命中（全部已定因） {fraction('top1_all_resolved')}。")
    print(f"已定因中的故障库覆盖 {fraction('known_mode_coverage')}；库外提示证据不足或冲突 {fraction('outside_cautious')}，库外过判 {fraction('outside_overcalled')}。")
    for state, label in (("insufficient_evidence", "证据不足"), ("conflicting_evidence", "证据冲突")):
        s = result["evidence"][state]
        print(f"专家判为{label} {s['total']} 宗，同类提示 {s['exact']} 宗，两类谨慎提示合计 {s['cautious']} 宗，过判 {s['overcalled']} 宗（其中证据充分 {s['confirmed']} 宗）。")
    for case, item in result["case_reviews"].items():
        if item["flags"]:
            print(f"复核 {case}  {'，'.join(REVIEW_FLAGS[flag] for flag in item['flags'])}。"
                  f" 系统 {item['primary_mode'] or '无首位候选'} / {item['predicted_status']}，"
                  f"独立评审 {item['reference_mode']} / {item['expert_evidence']}。")
    timing = result["time"]
    median = timing["median_minutes_saved"]
    print(f"配对用时 {timing['paired']} 宗，人工减辅助的中位差 " + (f"{median:g} 分钟。" if median is not None else "暂无。"))
    if timing["paired"]:
        print(f"使用工具后，{timing['faster']} 宗用时缩短，{timing['unchanged']} 宗持平，{timing['slower']} 宗用时增加。")
        for case, pair in timing["pairs"].items():
            if pair["minutes_saved"] < 0:
                print(f"  {case}  人工 {pair['manual_minutes']:g} 分钟，辅助 {pair['assisted_minutes']:g} 分钟，多用 {-pair['minutes_saved']:g} 分钟。")
    for key, description in [("excluded_reviews", "排除评审"), ("excluded_time_pairs_for_reviewed", "排除工时")]:
        for case, reason in result[key].items():
            print(f"{description}  {case}  {reason}")
    for row in result["ignored_rows"]:
        print(f"忽略批次外案例，第 {row['row']} 行  {row['case_id']}")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="command", required=True)
    prepare = sub.add_parser("freeze", help="Freeze an explicitly selected cohort and write a blank blind sheet")
    prepare.add_argument("--db", type=Path, required=True)
    prepare.add_argument("--case-id", action="append", required=True)
    prepare.add_argument("--out", type=Path, required=True)
    score = sub.add_parser("score", help="Compare frozen predictions with independently labelled cases")
    score.add_argument("--frozen", type=Path, required=True)
    score.add_argument("--labels", type=Path, required=True)
    score.add_argument("--json", action="store_true", help="Print the complete machine-readable report")
    args = cli.parse_args()
    try:
        if args.command == "freeze":
            freeze(args.db, args.case_id, args.out)
            print(f"已冻结 {len(args.case_id)} 宗。盲审表位于 {args.out / 'blind.csv'}；预测保存在同目录的 predictions.private.json。")
        else:
            result = evaluate(args.frozen, args.labels)
            if args.json:
                print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
            else:
                display(result)
    except (OSError, sqlite3.Error, csv.Error, ValueError, KeyError, TypeError) as exc:
        cli.exit(2, f"盲评失败：{exc}\n")


if __name__ == "__main__":
    main()
