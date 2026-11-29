import csv
import importlib.util
import json
import sqlite3
from pathlib import Path
from uuid import uuid4

import pytest

from forgepulse_api.services import pilot_store
from forgepulse_api.services.line_mapping import Incident, normalize

SCRIPT = Path(__file__).resolve().parents[3] / "evaluation" / "evaluate_pilot.py"
spec = importlib.util.spec_from_file_location("evaluate_pilot", SCRIPT)
review = importlib.util.module_from_spec(spec)
spec.loader.exec_module(review)


def write_csv(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=review.COLUMNS)
        writer.writeheader()
        writer.writerows(rows)


def write_snapshot(path, cases):
    snap = {"format": 1, "frozen_at": "2026-01-01T00:00:00+00:00",
            "mode_ids": ["FM-001", "FM-002"], "cases": {
                key: {"primary_mode": mode, "status": status, "input_sha256": "test"}
                for key, (mode, status) in cases.items()}}
    token = snap["cohort_id"] = review.cohort_digest(snap)
    path.write_text(json.dumps(snap))
    return token


@pytest.fixture
def incident(tmp_path, monkeypatch):
    path = tmp_path / "private.db"
    monkeypatch.setenv("FORGEPULSE_PILOT_DB", str(path))
    item = Incident(
        request_id=uuid4(), title="现场附件标题", sensor_csv="时间,温度\n2026-03-02 08:00,100",
        alarm_csv="时间,编码\n2026-03-02 08:00,DRY-122", start="2026-03-02 08:00",
        end="2026-03-02 08:01", profile={"line": "甲线", "station": "烘箱", "recipe":"A",
        "sensor_time": "时间", "points":{"dryer_zone_2_temp_c":{"column":"温度", "unit":"°C", "low":88, "high":92}},
        "alarm_columns":{"timestamp":"时间","alarm_code":"编码"}},
    )
    data, _ = normalize(item)
    case = pilot_store.save_import(item, data)
    repair = pilot_store.Repair(expected_revision=0, status="confirmed", cause="绝密人工结论",
                               action="绝密维修动作", verification="绝密复测", engineer="工程师")
    pilot_store.write_repair(case, data["manifest"], repair, "actor")
    return path, case


def test_freeze_and_score_never_read_repairs_or_leak_predictions(incident, tmp_path):
    db, case = incident
    with sqlite3.connect(db) as conn:
        conn.execute("ALTER TABLE repairs RENAME TO invisible_repairs")
    out = tmp_path / "session"
    review.freeze(db, [case], out)
    sheet = out / "blind.csv"
    with sheet.open(encoding="utf-8-sig") as stream:
        (blank,) = csv.DictReader(stream)
    assert blank["case_id"] == case and blank["cohort_id"]
    assert all(not v for k, v in blank.items() if k not in ("case_id", "cohort_id"))
    for private in ("FM-001", "烘箱", "绝密", "confirmed", "现场附件标题"):
        assert private not in sheet.read_text(encoding="utf-8-sig")
    frozen = out / "predictions.private.json"
    content = json.loads(frozen.read_text())
    mode = content["cases"][case]["primary_mode"]
    assert mode and "绝密" not in frozen.read_text()
    # Scoring still works when the original store is entirely unavailable.
    db.rename(db.with_suffix(".moved"))
    result = review.evaluate(frozen, sheet)
    assert result["incomplete"] == 1 and result["top1_known"] == review.ratio(0, 0)
    write_csv(sheet, [dict(blank, reviewer="独立评审员", reference_mode=mode, expert_evidence="sufficient")])
    assert review.evaluate(frozen, sheet)["top1_known"] == review.ratio(1, 1)
    content["cases"][case]["status"] = "changed"
    frozen.write_text(json.dumps(content))
    with pytest.raises(ValueError, match="冻结摘要"):
        review.evaluate(frozen, sheet)


def reimport(db, existing, **changes):
    with sqlite3.connect(db) as conn:
        (body,) = conn.execute("SELECT raw FROM incidents WHERE id=?", (existing,)).fetchone()
    raw = json.loads(body)
    profile_changes = {key: changes.pop(key) for key in ("line", "station") if key in changes}
    raw["profile"].update(profile_changes)
    raw.update(request_id=str(uuid4()), **changes)
    item = Incident.model_validate(raw)
    normalized, _ = normalize(item)
    return pilot_store.save_import(item, normalized)


def test_freeze_rejects_two_imports_of_one_incident(incident, tmp_path):
    db, first = incident
    second = reimport(db, first, title="重新整理", sensor_file="重新导出的点表.csv",
                      sensor_csv='\ufeff温度,时间\r\n"100", 2026-03-02 08:00\r\n',
                      alarm_csv="时间,编码\r\n2026-03-02 08:00,DRY-122\r\n",
                      start="2026-03-02T00:00:00Z", end="2026-03-02T00:01:00Z")
    assert first != second
    out = tmp_path / "round"
    with pytest.raises(ValueError, match="重复事故") as error:
        review.freeze(db, [first, second], out)
    assert first in str(error.value) and second in str(error.value)
    assert not out.exists()
    review.freeze(db, [second], out)


def test_incident_identity_accepts_old_raw_scope_and_preserves_row_multiplicity():
    raw = {"profile": {"line": "甲线", "station": "烘箱", "utc_offset": "+08:00"},
           "start": "2026-03-02 08:00", "end": "2026-03-02 08:01",
           "sensor_csv": "t,v\na,1\nb,2", "alarm_csv": "t,code\na,X\nb,Y"}
    expected = review._incident_identity({}, raw)
    reordered = dict(raw, sensor_csv="v,t\n2,b\n1,a", alarm_csv="t,code\nb,Y\na,X")
    assert review._incident_identity({}, reordered) == expected
    assert review._incident_identity({}, dict(raw, alarm_csv=raw["alarm_csv"]+"\na,X")) != expected


def test_freeze_names_case_with_missing_originals(incident, tmp_path):
    db, case = incident
    with sqlite3.connect(db) as conn:
        conn.execute("UPDATE incidents SET raw=json_remove(raw,'$.alarm_csv') WHERE id=?", (case,))
    out = tmp_path / "round"
    with pytest.raises(ValueError, match=case):
        review.freeze(db, [case], out)
    assert not out.exists()


def test_missing_alarm_source_can_be_frozen_but_cannot_duplicate_same_event(incident, tmp_path):
    db, original = incident
    partial = reimport(db, original, alarm_csv=None, alarm_file=None)
    review.freeze(db, [partial], tmp_path / "partial")
    for i, ids in enumerate(([partial, original], [original, partial])):
        with pytest.raises(ValueError, match="重复事故"):
            review.freeze(db, ids, tmp_path / f"duplicate-{i}")


@pytest.mark.parametrize("changes", [
    {"line": "乙线"}, {"station": "另一工位"}, {"end": "2026-03-02 08:02"},
    {"sensor_csv": "时间,温度\n2026-03-02 08:00,104"}, {"alarm_csv": "时间,编码\n2026-03-02 08:00,NEW"},
])
def test_freeze_keeps_distinct_incidents_with_similar_exports(incident, tmp_path, changes):
    db, first = incident
    second = reimport(db, first, **changes)
    out = tmp_path / "round"
    review.freeze(db, [first, second], out)
    assert set(json.loads((out / "predictions.private.json").read_text())["cases"]) == {first, second}


def test_freeze_explicit_cohort_rejects_partial_unknown_and_rehearsal(incident, tmp_path):
    db, case = incident
    out = tmp_path / "session"
    with pytest.raises(ValueError, match="没有导入"):
        review.freeze(db, [case, "demo-case-id"], out)
    with pytest.raises(ValueError, match="只指定一次"):
        review.freeze(db, [case, case], out)
    with sqlite3.connect(db) as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS rehearsal_cases(case_id TEXT PRIMARY KEY)")
        conn.execute("INSERT INTO rehearsal_cases VALUES (?)", (case,))
    with pytest.raises(ValueError, match="演练"):
        review.freeze(db, [case], out)
    assert not out.exists()


@pytest.mark.parametrize("column", ["raw", "normalized"])
def test_freeze_honors_recorded_rehearsal_source_without_index(incident, tmp_path, column):
    db, case = incident
    with sqlite3.connect(db) as conn:
        if column == "raw":
            conn.execute("UPDATE incidents SET raw=json_set(raw,'$.data_source','rehearsal') WHERE id=?", (case,))
        else:
            conn.execute("UPDATE incidents SET normalized=json_set(normalized,'$.manifest.data_source','rehearsal') WHERE id=?", (case,))
        conn.execute("DROP TABLE rehearsal_cases")
    out = tmp_path / "round"
    with pytest.raises(ValueError, match="演练"):
        review.freeze(db, [case], out)
    assert not out.exists()


def test_counts_missing_invalid_pending_outside_and_paired_time(tmp_path, capsys):
    frozen = tmp_path / "pred.json"
    labels = tmp_path / "labels.csv"
    cases = {
        "a": ("FM-001", "confirmed"), "b": ("FM-002", "provisional"),
        "c": (None, "insufficient_evidence"), "d": ("FM-001", "confirmed"),
        "e": (None, "conflicting_evidence"), "f": (None, "insufficient_evidence"),
        "g": ("FM-001", "confirmed"), "h": ("FM-001", "confirmed"), "i": (None, "insufficient_evidence"),
    }
    cohort = write_snapshot(frozen, cases)
    def row(case, mode, evidence, before="", after=""):
        return dict(cohort_id=cohort, case_id=case, reviewer="独立工程师", reference_mode=mode,
                    expert_evidence=evidence, manual_minutes=before, assisted_minutes=after)
    write_csv(labels, [
        row("a", "FM-001", "sufficient", "22", "10"), row("b", "FM-001", "sufficient", "10", "14"),
        row("c", "OUTSIDE", "conflicting_evidence", "12", "5"), row("d", "OUTSIDE", "insufficient_evidence", "6", "nan"),
        row("e", "PENDING", "conflicting_evidence", "4", "6"), row("f", "FM-777", "sufficient"),
        row("h", "FM-001", "sufficient"), row("h", "FM-002", "sufficient"),
        row("i", "", ""), row("extra", "FM-001", "sufficient"),
    ])
    result = review.evaluate(frozen, labels)
    assert (result["selected"], result["reviewed"], result["incomplete"], result["invalid"]) == (9, 5, 2, 2)
    assert (result["pending_cause"], result["known_cause"], result["outside_cause"]) == (1, 2, 2)
    assert result["top1_known"] == review.ratio(1, 2)
    assert result["top1_all_resolved"] == review.ratio(1, 4)
    assert result["known_mode_coverage"] == review.ratio(2, 4)
    assert result["outside_overcalled"] == review.ratio(1, 2)
    assert result["outside_cautious"] == review.ratio(1, 2)
    assert result["evidence"]["insufficient_evidence"] == dict(total=1, exact=0, cautious=0, overcalled=1, confirmed=1)
    assert result["evidence"]["conflicting_evidence"] == dict(total=2, exact=1, cautious=2, overcalled=0, confirmed=0)
    timing = result["time"]
    assert (timing["paired"], timing["median_minutes_saved"], timing["excluded_from_selected"]) == (4, 2.5, 5)
    assert (timing["faster"], timing["unchanged"], timing["slower"]) == (2, 0, 2)
    assert set(timing["pairs"]) == {"a", "b", "c", "e"}
    assert timing["pairs"]["b"] == {"manual_minutes": 10, "assisted_minutes": 14, "minutes_saved": -4}
    review.display(result)
    output = capsys.readouterr().out
    assert set(result["case_reviews"]) == {"a", "b", "c", "d", "e"}
    assert result["case_reviews"]["a"]["flags"] == []
    assert result["case_reviews"]["b"] == {
        "reference_mode": "FM-001", "primary_mode": "FM-002", "expert_evidence": "sufficient",
        "predicted_status": "provisional", "flags": ["wrong_primary"]}
    assert result["case_reviews"]["c"]["flags"] == ["different_caution"]
    assert result["case_reviews"]["d"]["flags"] == ["outside_overcalled", "evidence_overcalled"]
    assert result["case_reviews"]["e"]["flags"] == []
    assert "复核 b" in output and "首位候选与独立结论不同" in output
    assert "2 宗用时增加" in output
    assert "b  人工 10 分钟，辅助 14 分钟，多用 4 分钟" in output
    assert "e  人工 4 分钟，辅助 6 分钟，多用 2 分钟" in output
    assert result["excluded_time_pairs_for_reviewed"] == {"d": "missing_or_invalid_pair"}
    assert result["excluded_reviews"] == {"f": "invalid_label", "g":"missing_row", "h":"duplicate_rows", "i":"incomplete_review"}
    assert len(result["ignored_rows"]) == 1 and result["ignored_rows"][0]["case_id"] == "extra"


def test_revealed_review_identifies_missing_candidate_and_preserves_pending_reference(tmp_path):
    frozen, labels = tmp_path / "pred.json", tmp_path / "labels.csv"
    cohort = write_snapshot(frozen, {"a": (None, "insufficient_evidence"), "b": ("FM-001", "confirmed")})
    base = dict(cohort_id=cohort, reviewer="工程师", expert_evidence="sufficient")
    write_csv(labels, [dict(base, case_id="a", reference_mode="FM-001"),
                       dict(base, case_id="b", reference_mode="PENDING")])
    result = review.evaluate(frozen, labels)
    assert result["case_reviews"]["a"]["flags"] == ["no_primary", "cautious_on_sufficient"]
    assert result["case_reviews"]["b"]["flags"] == []
    assert result["top1_known"] == review.ratio(0, 1)


def test_equal_and_unpaired_times_preserve_review_denominators(tmp_path):
    frozen, labels = tmp_path / "pred.json", tmp_path / "labels.csv"
    cohort = write_snapshot(frozen, {"a": (None, "conflicting_evidence")})
    row = dict(cohort_id=cohort, case_id="a", reviewer="评审员", reference_mode="PENDING",
               expert_evidence="conflicting_evidence", manual_minutes="10.5")
    write_csv(labels, [dict(row, assisted_minutes="10.5")])
    result = review.evaluate(frozen, labels)
    assert result["time"]["unchanged"] == 1 and result["time"]["pairs"]["a"]["minutes_saved"] == 0
    write_csv(labels, [dict(row, assisted_minutes="")])
    result = review.evaluate(frozen, labels)
    assert result["reviewed"] == 1 and result["pending_cause"] == 1
    assert result["time"] == dict(paired=0, median_minutes_saved=None, excluded_from_selected=1,
                                  faster=0, unchanged=0, slower=0, pairs={})


def test_wrong_cohort_is_rejected(tmp_path):
    frozen = tmp_path / "pred.json"
    labels = tmp_path / "labels.csv"
    write_snapshot(frozen, {"a":("FM-001","confirmed")})
    write_csv(labels, [dict(cohort_id="other", case_id="a")])
    with pytest.raises(ValueError, match="不属于"):
        review.evaluate(frozen, labels)

@pytest.mark.parametrize("reordered", [False, True])
def test_freeze_detects_unmarked_historical_builtin_without_mutating_the_database(incident,tmp_path,reordered):
    db, case = incident
    fixture = Path(__file__).resolve().parents[2] / "frontend/src/lib/coating-rehearsal.json"
    bodies = json.loads(fixture.read_text())
    if reordered:
        for name, table in bodies.items():
            header, *rows = list(csv.reader(table.splitlines()))
            bodies[name] = "\n".join(",".join(row[::-1]) for row in [header, *reversed(rows)])
    # Simulate an old database without the provenance schema, with user-supplied
    # filenames and title. Detection must work without a migration or a write.
    with sqlite3.connect(db) as conn:
        old = json.loads(conn.execute("SELECT raw FROM incidents WHERE id=?", (case,)).fetchone()[0])
        old.update(sensor_csv="\ufeff"+bodies["sensor_csv"].replace("\n","\r\n")+"\r\n",
                   alarm_csv=bodies["alarm_csv"]+"\n", title="现场独立审核")
        conn.execute("UPDATE incidents SET raw=? WHERE id=?", (json.dumps(old), case))
        conn.execute("DROP TABLE rehearsal_cases")
    out=tmp_path / "round"
    with pytest.raises(ValueError, match="内置演练"):
        review.freeze(db,[case],out)
    assert not out.exists()
    with sqlite3.connect(db) as conn:
        assert not conn.execute("SELECT 1 FROM sqlite_master WHERE name='rehearsal_cases'").fetchone()
