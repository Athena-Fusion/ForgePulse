from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi import HTTPException

from forgepulse_api import pilot
from forgepulse_api.security import Principal
from forgepulse_api.services import pilot_store as store


@pytest.fixture
def archive(tmp_path, monkeypatch):
    monkeypatch.setenv("FORGEPULSE_PILOT_DB", str(tmp_path / "test.db"))
    with store.database() as db:
        for case_id, title, line, station in [
            ("pilot-a", "一号烘箱复查", "一线", "烘箱"),
            ("pilot-b", "风机复查", "二线", "排风"),
        ]:
            db.execute("INSERT INTO incidents VALUES (?,?,?,?,?,?,?,?,?)",
                       (case_id, "p", title, line, station, "{}", "{}", "", ""))

    def save(case_id, revision, status, cause, action, line, station, engineer="李工"):
        repair = store.Repair(expected_revision=revision, status=status, cause=cause,
                              ruled_out="已排除供电", action=action, verification="复测20分钟", engineer=engineer)
        return store.write_repair(case_id, {"line": line, "station": station}, repair, engineer)

    save("pilot-a", 0, "confirmed", "曾怀疑温度探头", "更换探头", "一线", "烘箱")
    save("pilot-a", 1, "unresolved", "", "复查接地线", "一线", "烘箱")
    save("pilot-b", 0, "confirmed", "变频器接点松动", "紧固AIR_20%接点", "二线", "排风")
    save("demo-a", 0, "confirmed", "演练接点", "样例操作", "一线", "演示工位")
    return save


def test_latest_only_and_source_isolation(archive):
    confirmed = store.search_repairs(source="pilot", status="confirmed")
    assert [row["case_id"] for row in confirmed["items"]] == ["pilot-b"]
    assert {r["station"] for r in confirmed["locations"]} == {"烘箱", "排风"}
    assert not store.search_repairs(source="pilot", query="温度探头")["total"]
    assert not store.search_repairs(source="demo", query="变频器")["total"]
    demo = store.search_repairs(source="demo", query="跨季度演练", sample_titles={"demo-a": "跨季度演练"})
    assert [r["title"] for r in demo["items"]] == ["跨季度演练"]


def test_filters_terms_and_literal_punctuation(archive):
    result = store.search_repairs(source="pilot", query="一号 供电 李工", line="一线", station="烘箱")
    assert result["total"] == 1
    assert result["items"][0]["revision"] == 2
    assert result["items"][0]["status"] == "unresolved"
    assert not store.search_repairs(source="pilot", query="一号", station="排风")["total"]
    assert store.search_repairs(source="pilot", query="air_20%")["total"] == 1
    assert store.search_repairs(source="pilot", query="%")["total"] == 1
    assert store.search_repairs(source="pilot", query="20分钟")["total"] == 2


def test_stable_pagination_across_a_read_only_collection(archive):
    with ThreadPoolExecutor() as executor:
        pages = list(executor.map(lambda offset: store.search_repairs(source="pilot", offset=offset, limit=1), [0, 1, 2]))
    assert [p["total"] for p in pages] == [2, 2, 2]
    assert [r["case_id"] for p in pages for r in p["items"]] == ["pilot-b", "pilot-a"]
    assert all("author" not in item for p in pages for item in p["items"])


def test_archive_requires_enabled_pilot(monkeypatch):
    monkeypatch.delenv("FORGEPULSE_PILOT_DB", raising=False)
    with pytest.raises(HTTPException) as error:
        pilot.reader(Principal("viewer", "viewer", False))
    assert error.value.status_code == 404
