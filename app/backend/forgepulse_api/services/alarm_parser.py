"""Alarm parser – parse alarm CSV into structured events."""

from __future__ import annotations

from datetime import datetime
from typing import Any


RECOVERY_STATES = {"recovered", "clear", "cleared", "resolved", "return to normal", "恢复", "已恢复", "解除", "已解除", "消警", "复归"}


def parse_alarms(alarm_rows: list[dict[str, str]]) -> list[dict[str, Any]]:
    """Convert raw alarm CSV rows into structured alarm events.

    Returns a list of dicts with keys:
      - alarm_code, severity, message, status, timestamp
    """
    events: list[dict[str, Any]] = []
    for row in alarm_rows:
        code = row.get("alarm_code", "").strip()
        if not code:
            continue
        status = row.get("status", "unknown").strip()
        ref = row.get("source_ref")
        if "source_row" in row:
            ref = f"CSV 行 {row['source_row']} · 原始报警码 {row['source_code']}"
            if status:
                ref += f" · 原始状态 {status}"
            if row.get("source_time"):
                ref += f" · {row['source_time']}"
        if status.casefold() in RECOVERY_STATES:
            status = "recovered"
        events.append({
            "alarm_code": code,
            "severity": row.get("severity", "info").strip(),
            "message": row.get("message", "").strip(),
            "status": status or "unknown",
            "timestamp": row.get("timestamp", "").strip(),
            **({"source_ref": ref} if ref else {}),
        })
    # Sort by timestamp
    events.sort(key=lambda e: datetime.fromisoformat(e["timestamp"]))
    return events


def get_alarm_by_code(events: list[dict[str, Any]], code: str) -> list[dict[str, Any]]:
    """Filter alarm events by alarm code."""
    return [e for e in events if e["alarm_code"] == code]
