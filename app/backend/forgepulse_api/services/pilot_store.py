"""Local pilot data. Imports and mapping snapshots commit together; repairs are append-only."""
import hashlib
import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator

from .rehearsal import known_rehearsal
from .line_mapping import Incident, Name, PilotModel


class Conflict(ValueError):
    pass


class Repair(PilotModel):
    expected_revision: int = Field(ge=0)
    status: Literal["confirmed", "unresolved"]
    cause: str = Field(max_length=2000)
    ruled_out: str = Field(default="", max_length=2000)
    action: str = Field(max_length=4000)
    verification: str = Field(max_length=4000)
    engineer: Name
    fault_mode_id: str = Field(default="", max_length=30)

    @model_validator(mode="after")
    def validate_text(self):
        if not self.action.strip() or not self.verification.strip():
            raise ValueError("请记录处置经过和验证结果或待查事项")
        if self.status == "confirmed" and not self.cause.strip():
            raise ValueError("确认根因时须填写实际原因")
        return self


def enabled():
    return bool(os.getenv("FORGEPULSE_PILOT_DB", "").strip())


def _index_legacy_rehearsals(db):
    version = "builtin-coating-provenance-v2"
    if db.execute("SELECT 1 FROM pilot_migrations WHERE name=?", (version,)).fetchone():
        return
    db.execute("BEGIN IMMEDIATE")
    # Competing initial connections may have observed the same pending migration.
    if db.execute("INSERT OR IGNORE INTO pilot_migrations VALUES (?)", (version,)).rowcount:
        rows = db.execute("""
            SELECT i.id, json_extract(i.raw, '$.sensor_csv'), json_extract(i.raw, '$.alarm_csv'),
                   json_extract(i.raw, '$.data_source'),
                   CASE WHEN json_valid(i.normalized) THEN json_extract(i.normalized, '$.manifest.data_source') END
            FROM incidents i LEFT JOIN rehearsal_cases h ON h.case_id=i.id
            WHERE h.case_id IS NULL AND json_valid(i.raw)
        """)
        for case_id, sensors, alarms, source, normalized_source in rows:
            if "rehearsal" in (source, normalized_source) or known_rehearsal(sensors, alarms):
                db.execute("INSERT OR IGNORE INTO rehearsal_cases VALUES (?)", (case_id,))
    db.commit()


@contextmanager
def database():
    path = Path(os.environ["FORGEPULSE_PILOT_DB"]).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS profiles (
                id TEXT PRIMARY KEY, body TEXT NOT NULL, created TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS incidents (
                id TEXT PRIMARY KEY, profile_id TEXT NOT NULL, title TEXT NOT NULL,
                line TEXT NOT NULL, station TEXT NOT NULL, raw TEXT NOT NULL,
                normalized TEXT NOT NULL, digest TEXT NOT NULL, created TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS rehearsal_cases (case_id TEXT PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS pilot_migrations (name TEXT PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS repair_reports (
                digest TEXT PRIMARY KEY, report TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS repairs (
                case_id TEXT NOT NULL, revision INTEGER NOT NULL, body TEXT NOT NULL,
                line TEXT NOT NULL, station TEXT NOT NULL, recorded TEXT NOT NULL, author TEXT NOT NULL,
                PRIMARY KEY (case_id, revision)
            );
        """)
        _index_legacy_rehearsals(conn)
        yield conn
        conn.commit()
    finally:
        conn.close()


def encode(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def save_import(incident: Incident, data: dict):
    raw = encode(incident.model_dump(mode="json", exclude_none=True))
    profile = encode(incident.profile.model_dump(exclude_none=True))
    profile_id = digest(profile)
    case_id = data["manifest"]["case_id"]
    now = datetime.now(timezone.utc).isoformat()
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        current = db.execute("SELECT digest FROM incidents WHERE id=?", (case_id,)).fetchone()
        if current:
            if current["digest"] == digest(raw):
                return case_id
            raise Conflict("本次导入编号已有不同内容，请新建导入")
        db.execute("INSERT OR IGNORE INTO profiles VALUES (?, ?, ?)", (profile_id, profile, now))
        db.execute("INSERT INTO incidents VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                   (case_id, profile_id, incident.title, incident.profile.line, incident.profile.station,
                    raw, encode(data), digest(raw), now))
        if data["manifest"].get("data_source") == "rehearsal":
            db.execute("INSERT INTO rehearsal_cases (case_id) VALUES (?)", (case_id,))
    return case_id


def profiles():
    with database() as db:
        rows = db.execute("""
            SELECT p.id, p.created, p.body, COUNT(i.id) > 0 AND COUNT(i.id) = COUNT(h.case_id) AS rehearsal_only
            FROM profiles p LEFT JOIN incidents i ON i.profile_id=p.id
            LEFT JOIN rehearsal_cases h ON h.case_id=i.id
            GROUP BY p.id ORDER BY p.created DESC
        """)
        return [dict(id=row["id"], created=row["created"], profile=json.loads(row["body"]),
                     rehearsal_only=bool(row["rehearsal_only"])) for row in rows]


def cases():
    with database() as db:
        return [dict(case_id=row["id"], title=row["title"], title_zh=row["title"], line=row["line"],
                     station=row["station"], industry="battery manufacturing", pilot=True, rehearsal=bool(row["rehearsal"]))
                for row in db.execute("""SELECT i.id,i.title,i.line,i.station, h.case_id IS NOT NULL AS rehearsal
                                        FROM incidents i LEFT JOIN rehearsal_cases h ON h.case_id=i.id
                                        ORDER BY i.created DESC""")]


def imported(case_id, *, raw=False):
    if not enabled() or not case_id.startswith("pilot-"):
        return None
    with database() as db:
        column = "raw" if raw else "normalized"
        row = db.execute(f"SELECT {column} FROM incidents WHERE id=?", (case_id,)).fetchone()
        return json.loads(row[0]) if row else None


def entry(row):
    return dict(case_id=row["case_id"], revision=row["revision"], recorded=row["recorded"],
                **json.loads(row["body"]))


def write_repair(case_id, manifest, repair: Repair, author, *, diagnosis_record=None):
    fields = repair.model_dump(exclude={"expected_revision"})
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM repairs WHERE case_id=? ORDER BY revision DESC LIMIT 1", (case_id,)).fetchone()
        revision = row["revision"] if row else 0
        if row and row["author"] == author and repair.expected_revision in (revision - 1, revision):
            previous = json.loads(row["body"])
            previous.pop("diagnosis_at_save", None)
            if fields == previous:
                return entry(row)
        if repair.expected_revision != revision:
            raise Conflict("记录已被其他工程师更新，请读取最新版本后再保存")
        if diagnosis_record is not None:
            summary, report = diagnosis_record
            fingerprint = digest(report)
            db.execute("INSERT OR IGNORE INTO repair_reports VALUES (?, ?)", (fingerprint, report))
            fields["diagnosis_at_save"] = {**summary, "report_sha256": fingerprint}
        body = encode(fields)
        now = datetime.now(timezone.utc).isoformat()
        db.execute("INSERT INTO repairs VALUES (?, ?, ?, ?, ?, ?, ?)",
                   (case_id, revision+1, body, manifest["line"], manifest["station"], now, author))
        return dict(case_id=case_id, revision=revision+1, recorded=now, **json.loads(body))


def saved_diagnosis_report(case_id: str, revision: int) -> str | None:
    with database() as db:
        row = db.execute("""
            SELECT s.report FROM repairs r JOIN repair_reports s
              ON s.digest = json_extract(r.body, '$.diagnosis_at_save.report_sha256')
            WHERE r.case_id = ? AND r.revision = ?
        """, (case_id, revision)).fetchone()
        return row["report"] if row else None


def latest_repair(case_id):
    with database() as db:
        row = db.execute("SELECT * FROM repairs WHERE case_id=? ORDER BY revision DESC LIMIT 1", (case_id,)).fetchone()
        return entry(row) if row else None


# The public samples and explicitly marked rehearsal imports share the demo collection.
# Legacy imports have no provenance marker and retain their original pilot membership.
_REPAIR_SOURCE_TABLES = """
    LEFT JOIN incidents i ON i.id = r.case_id
    LEFT JOIN rehearsal_cases h ON h.case_id = r.case_id
"""
_IS_PLANT_REPAIR = "(i.id IS NOT NULL AND h.case_id IS NULL)"
_CASE_ORIGIN = """CASE
    WHEN i.id IS NULL THEN 'registered'
    WHEN h.case_id IS NOT NULL THEN 'rehearsal'
    WHEN json_extract(i.raw, '$.data_source') = 'plant' THEN 'plant'
    ELSE 'unmarked' END"""


def _case_origin(db, case_id):
    return db.execute(
        f"SELECT {_CASE_ORIGIN} FROM (SELECT ? AS case_id) r {_REPAIR_SOURCE_TABLES}", (case_id,),
    ).fetchone()[0]


def case_origin(case_id):
    if not enabled():
        return "registered"
    with database() as db:
        return _case_origin(db, case_id)


def repair_records(case_id, manifest, mode_ids, *, pilot):
    with database() as db:
        origin = _case_origin(db, case_id)
        pilot = pilot and origin in {"plant", "unmarked"}
        history = [entry(row) for row in db.execute(
            "SELECT * FROM repairs WHERE case_id=? ORDER BY revision DESC", (case_id,))]
        rows = db.execute(f"""
            SELECT r.* FROM repairs r JOIN
                (SELECT case_id, MAX(revision) AS revision FROM repairs GROUP BY case_id) latest
            USING(case_id,revision) {_REPAIR_SOURCE_TABLES}
            WHERE r.case_id != ? AND {_IS_PLANT_REPAIR} = ?
            ORDER BY r.recorded DESC
        """, (case_id, int(pilot)))
        related = []
        for row in rows:
            repair = entry(row)
            if repair["status"] != "confirmed":
                continue
            reasons = []
            if row["line"] == manifest["line"] and row["station"] == manifest["station"]:
                reasons.append("同产线、同工位")
            if repair["fault_mode_id"] in mode_ids:
                reasons.append("与当前候选的故障模式一致")
            if reasons:
                related.append(dict(**repair, reasons=reasons, origin=_case_origin(db, row["case_id"])))
            if len(related) == 5:
                break
    return {"source": "pilot" if pilot else "demo", "origin": origin, "history": history, "related": related}


def search_repairs(*, source, status="", query="", line="", station="", offset=0,
                   limit=20, sample_titles=None):
    """Search the latest revision of each case in one source collection."""
    source_condition = _IS_PLANT_REPAIR if source == "pilot" else "NOT " + _IS_PLANT_REPAIR
    latest = f"""
        FROM repairs r
        {_REPAIR_SOURCE_TABLES}
        WHERE {source_condition} AND r.revision = (
            SELECT MAX(prev.revision) FROM repairs prev WHERE prev.case_id = r.case_id
        )
    """
    # Keep title lookup out of the incident payload: source files can be several MB each.
    title = "COALESCE(i.title, sample_title(r.case_id), r.case_id)"
    conditions = []
    params = []
    for field, value in (("r.line", line), ("r.station", station), ("json_extract(r.body, '$.status')", status)):
        if value:
            conditions.append(field + " = ?")
            params.append(value)
    if query.strip():
        text_fields = [title, "r.case_id", "r.line", "r.station"]
        text_fields.extend(
            f"COALESCE(json_extract(r.body, '$.{key}'), '')"
            for key in ("cause", "ruled_out", "action", "verification", "engineer", "fault_mode_id")
        )
        searchable = "lower(" + " || char(10) || ".join(text_fields) + ")"
        # instr treats operator-entered %, _ and quotes literally.
        for term in dict.fromkeys(query.split()):
            conditions.append(f"instr({searchable}, lower(?)) > 0")
            params.append(term)
    match_rows = latest + "".join(" AND " + condition for condition in conditions)
    with database() as db:
        db.create_function("sample_title", 1, (sample_titles or {}).get)
        db.execute("BEGIN")
        locations = [dict(row) for row in db.execute(
            "SELECT DISTINCT r.line, r.station " + latest + " ORDER BY r.line, r.station"
        )]
        total = db.execute("SELECT COUNT(*) " + match_rows, params).fetchone()[0]
        rows = db.execute(
            f"SELECT r.*, {title} AS title " + match_rows
            + " ORDER BY r.recorded DESC, r.case_id LIMIT ? OFFSET ?", [*params, limit, offset],
        )
        # Look inside historical import JSON only for the cases on this page.
        items = [dict(**entry(row), title=row["title"], line=row["line"], station=row["station"],
                      origin=_case_origin(db, row["case_id"])) for row in rows]
    return {"source": source, "total": total, "locations": locations, "items": items}
