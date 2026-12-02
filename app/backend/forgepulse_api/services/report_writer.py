"""Report writer – render diagnosis as Markdown."""

from __future__ import annotations

from forgepulse_api import __version__
from forgepulse_api.schemas import Diagnosis
from .diagnosis import _load_fault_modes
from .reference_run import report_lines


def render_markdown_report(diagnosis: Diagnosis, *, origin: str | None = None, repair: dict | None = None) -> str:
    sources = {"registered": "注册样例", "rehearsal": "演练导入", "plant": "现场导入", "unmarked": "试点导入（来源未标注）"}
    origin = origin or ("unmarked" if diagnosis.mapping_profile else "registered")
    lines = [
        f"# Diagnosis Report: {diagnosis.case_id}",
        "",
        f"**ForgePulse 版本**：{__version__}",
        f"**案例来源**：{sources[origin]}",
        f"**Diagnosis status:** `{diagnosis.diagnosis_status}`",
        "",
        "## Incident Summary",
        diagnosis.incident_summary,
        "",
    ]

    if repair:
        snapshot = repair.get("diagnosis_at_save")
        mode = repair.get("fault_mode_id")
        mode_name = next((item["title_zh"] for item in _load_fault_modes() if item["fault_mode_id"] == mode), "")
        archived = f"{mode} · {mode_name}" if mode_name else (mode or "未选择故障模式")
        if snapshot:
            primary = snapshot["primary"]
            candidate = f"{primary['mode']} · {primary['title']}（{primary['score']:g}/100）" if primary else "无首位候选"
            context = [f"- 保存时的规则诊断：ForgePulse {snapshot['version']} · {snapshot['status']}",
                       f"- 系统首位候选：{candidate}", f"- 当时诊断原文 SHA-256：{snapshot['report_sha256']}"]
        else:
            context = ["- 保存时的诊断：该历史版本未留存"]
        lines.extend([
            f"## 维修结果 · 第 {repair['revision']} 版",
            *context,
            f"- 工程师归档故障模式：{archived}",
            f"- 调查状态：{'已确认' if repair['status'] == 'confirmed' else '待查'}",
            f"- 实际原因：{repair['cause'] or '根因待核验'}",
        ])
        if repair.get("ruled_out"):
            lines.append(f"- 已排除：{repair['ruled_out']}")
        lines.extend([f"- 处置经过：{repair['action']}", f"- 验证结果：{repair['verification']}",
                      f"- 工程师：{repair['engineer']} · {repair['recorded']}", ""])

    if diagnosis.mapping_profile:
        profile = diagnosis.mapping_profile
        lines.extend(["## 产线映射", f"{profile['line']} · {profile['station']} · {profile['recipe']}",
                      f"无时区时间偏移：UTC{profile['utc_offset']}", ""])
        if profile.get("sensor_date"):
            lines.append(f"采样日期列 {profile['sensor_date']}（{profile['sensor_date_order']}），时刻列 {profile['sensor_time']}。")
        for field, point in profile["points"].items():
            limits = (f"标准单位上下限 {point['low']}–{point['high']}"
                      if point.get("low") is not None and point.get("high") is not None
                      else "仅观测，配方上下限未提供")
            lines.append(f"- {point['column']} ({point['unit']}) → {field}，{limits}")
        lines.append("")

    if diagnosis.reference_comparison:
        lines.extend(report_lines(diagnosis.reference_comparison))

    if trace := diagnosis.material_trace:
        lines.extend(["## 卷料复核", f"台账 {trace.file} · {trace.line} / {trace.station}",
                      f"本工位 {trace.station_rows} / {trace.total_rows} 条记录。以下重叠区间为 UTC 时间，质量判定需核对检测或取样记录。"])
        for match in trace.matches:
            batch = f" · 批次 {match.batch}" if match.batch else ""
            lines.append(f"- {match.roll_id}{batch} · 第 {match.row} 行 · {match.start} 至 {match.end}"
                         f"（原始上下卷时间 {match.original_start} 至 {match.original_end}）")
        if not trace.matches:
            lines.append("- 事故窗口内未匹配到卷号")
        for label, spans in (("台账空档", trace.gaps), ("多条记录重叠", trace.overlaps)):
            lines.extend(f"- {label} · {span.start} 至 {span.end}" for span in spans)
        if trace.end_record_count != 1:
            lines.append(f"- 末次采样时刻匹配到 {trace.end_record_count} 条台账记录，需人工核对")
        lines.append("")
    elif diagnosis.mapping_profile:
        lines.extend(["## 卷料复核", "本案未附卷料台账，无法定位卷号。", ""])

    if diagnosis.primary_root_cause:
        lines.extend([
            "## Primary Root Cause" if diagnosis.diagnosis_status == "confirmed" else "## Leading Candidate (Unconfirmed)",
            f"**{diagnosis.primary_root_cause.title}** "
            f"(evidence match: {diagnosis.primary_root_cause.evidence_match_score:g}/100)",
            "",
            diagnosis.primary_root_cause.why_ranked,
            "",
        ])

    if diagnosis.missing_evidence:
        lines.append("## Missing Evidence")
        lines.extend(f"- {item}" for item in diagnosis.missing_evidence)
        lines.append("")

    if diagnosis.conflicting_evidence:
        lines.append("## Conflicting Evidence")
        lines.extend(f"- {item}" for item in diagnosis.conflicting_evidence)
        lines.append("")

    # Data Quality
    if diagnosis.data_quality:
        dq = diagnosis.data_quality
        lines.append("## Data Quality")
        lines.append(f"- Sensor rows: {dq.sensor_rows}")
        if dq.sensor_value_counts:
            actual = sum(dq.sensor_value_counts.values())
            total = len(dq.sensor_value_counts) * dq.sensor_rows
            lines.append(f"- 已导入采样行中的有效读数：{actual}/{total}")
            for field, count in dq.sensor_value_counts.items():
                if count < dq.sensor_rows:
                    lines.append(f"  - {field}: {count}/{dq.sensor_rows}")
        lines.append(f"- Alarm events: {dq.alarm_events}" if dq.alarm_source_available else "- 报警原件未提供，窗口内事件数未知。")
        lines.append(f"- SOP sections: {dq.sop_sections}")
        lines.append(f"- Maintenance records: {dq.maintenance_records}")
        if dq.missing_fields:
            lines.append(f"- ⚠ Missing fields: {', '.join(dq.missing_fields)}")
        if dq.warnings:
            for w in dq.warnings:
                lines.append(f"- ⚠ {w}")
        lines.append("")

    # Diagnostic Process
    if diagnosis.diagnostic_process:
        lines.append("## Diagnostic Process")
        for step in diagnosis.diagnostic_process:
            status_icon = "✅" if step.status == "completed" else "⏭" if step.status == "skipped" else "❌"
            duration = f" ({step.duration_ms:.0f}ms)" if step.duration_ms else ""
            lines.append(f"- {status_icon} **{step.step}**{duration}: {step.detail}")
        lines.append("")

    # Timeline
    lines.append("## Event Timeline")
    for evt in diagnosis.timeline:
        references = ", ".join(evt.evidence_ids)
        lines.append(f"- **{evt.timestamp}** [{evt.severity}] {evt.title}: {evt.detail} ({references})")

    lines.append("")
    lines.append("## Root Cause Candidates")
    lines.append("Evidence match points (0–100) summarize rule support. Weights: alarms 30, sensors 25, SOP 20, maintenance 15, shift notes 10. Secondary factors are capped at 82 and quality effects at 74. Insufficient or conflicting evidence caps the score at 49 or 59. No field probability calibration has been performed.")
    for rc in diagnosis.root_cause_candidates:
        lines.append(f"### {rc.candidate_id}: {rc.title}")
        lines.append(f"- **Evidence match score**: {rc.evidence_match_score:g}/100 | **Priority**: {rc.priority}")
        if rc.fault_mode_id:
            lines.append(f"- **Fault Mode**: {rc.fault_mode_id}")
        lines.append(f"- **Diagnostic Role**: {rc.diagnostic_role}")
        if rc.score_breakdown:
            sb = rc.score_breakdown
            lines.append(f"- **Score Breakdown**: alarm={sb.alarm_match:.2f}, sensor={sb.sensor_correlation:.2f}, "
                         f"sop={sb.sop_match:.2f}, maint={sb.maintenance_similarity:.2f}, "
                         f"note={sb.operator_note_match:.2f} → total={sb.total:.2f}")
        lines.append(f"- **Evidence**: {', '.join(rc.evidence_ids)}")
        lines.append(f"- **Rationale**: {rc.rationale}")
        lines.append(f"- **Why Ranked**: {rc.why_ranked}")
        if rc.missing_evidence:
            lines.append(f"- **Missing Evidence**: {', '.join(rc.missing_evidence)}")
        lines.append("")

    if diagnosis.contributing_factors:
        lines.append("## Contributing Factors")
        for item in diagnosis.contributing_factors:
            lines.append(f"- **{item.candidate_id}** {item.title} (evidence match {item.evidence_match_score:g}/100)")
        lines.append("")

    if diagnosis.downstream_effects:
        lines.append("## Downstream Effects and Business Risks")
        for item in diagnosis.downstream_effects:
            lines.append(f"- **{item.candidate_id}** {item.title} (evidence match {item.evidence_match_score:g}/100)")
        lines.append("")

    # Evidence
    lines.append("## Evidence")
    for ev in diagnosis.evidence:
        ts = f" at {ev.timestamp}" if ev.timestamp else ""
        fld = f" [{ev.field}]" if ev.field else ""
        val = f" = {ev.value}" if ev.value else ""
        origin = f" · {ev.source_ref}" if ev.source_ref else ""
        lines.append(f"- **{ev.id}** ({ev.source}{ts}): {ev.summary}{fld}{val}{origin}")

    # Evidence Graph
    if diagnosis.evidence_links:
        lines.append("")
        lines.append("## Evidence Graph")
        for link in diagnosis.evidence_links:
            lines.append(f"- {link.source_id} --[{link.relation}]--> {link.target_id}")

    # Actions
    lines.append("")
    lines.append("## Recommended Actions")
    for act in diagnosis.recommended_actions:
        role_tag = f" [{act.role}]" if act.role else ""
        lines.append(f"- **{act.action_id}** ({act.type}){role_tag}: {act.title}")
        lines.append(f"  {act.detail}")
        if act.linked_candidate_ids:
            lines.append(f"  Linked: {', '.join(act.linked_candidate_ids)}")

    # Work Order
    if diagnosis.work_order_draft:
        wo = diagnosis.work_order_draft
        lines.append("")
        lines.append("## Work Order Draft")
        lines.append(f"**{wo.title}** (priority: {wo.priority}, assignee: {wo.assignee_role})")
        lines.append("")
        lines.append("**Tasks:**")
        for t in wo.tasks:
            lines.append(f"  1. {t}")
        if wo.safety_notes:
            lines.append("**Safety:**")
            for s in wo.safety_notes:
                lines.append(f"  ⚠ {s}")

    # Value Estimates
    if diagnosis.value_estimates:
        lines.append("")
        lines.append("## Business Value Estimates")
        for ve in diagnosis.value_estimates:
            lines.append(f"### {ve.metric}")
            lines.append(f"- **Baseline**: {ve.baseline}")
            lines.append(f"- **Projected**: {ve.projected}")
            lines.append(f"- **Assumption**: {ve.assumption}")
            lines.append(f"- **Configured**: {'yes' if ve.configured else 'no'}")
            lines.append("")

    if diagnosis.agent_decisions:
        lines.append("## Agent Decisions")
        for decision in diagnosis.agent_decisions:
            lines.append(f"- **{decision.state}** -> `{decision.decision}`: {decision.reason}")
        lines.append("")

    # Postmortem
    lines.append("")
    lines.append("## Postmortem Summary")
    lines.append(diagnosis.postmortem_summary)

    lines.append("")
    lines.append("## Limitations")
    lines.extend(f"- {item}" for item in diagnosis.limitations)

    return "\n".join(lines) + "\n"
