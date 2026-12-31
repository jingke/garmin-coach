"""导出 API：csv/json 双格式、BOM、文件名、days 钳制、跨用户隔离。"""
import tempfile
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import main, storage
from app.storage import connect

_tmpdir = tempfile.mkdtemp()
main.DB = Path(_tmpdir) / "test.db"
storage.init_db(main.DB)

client = TestClient(main.app)


def _act(act_id, sport="running", user_id=storage.config.ANON_USER):
    a = {
        "activityId": act_id,
        "activityName": f"run {act_id}",
        "startTimeLocal": "2026-09-01 06:30:00",
        "activityType": {"typeKey": sport},
        "distance": 10000.0,
        "duration": 3300.0,
        "averageHR": 152.0,
        "maxHR": 178.0,
        "calories": 620.0,
    }
    storage.upsert_activity(main.DB, a, user_id=user_id)


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.setattr("app.config.AUTH_ENABLED", False)
    with connect(main.DB) as conn:
        conn.execute("DELETE FROM activities")
        conn.execute("DELETE FROM daily_summaries")
    yield


def test_export_activities_csv():
    _act(1)
    _act(2)
    r = client.get("/api/export/activities", params={"format": "csv"})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    today = date.today().strftime("%Y%m%d")
    assert "garmin_activities_" + today in r.headers["content-disposition"]
    assert r.text.startswith("\ufeff")
    lines = r.text.lstrip("\ufeff").splitlines()
    assert lines[0].startswith("activity_id,")
    assert len(lines) == 3


def test_export_activities_json():
    _act(1)
    r = client.get("/api/export/activities", params={"format": "json"})
    assert r.status_code == 200
    data = r.json()
    assert len(data["items"]) == 1
    assert data["items"][0]["activity_id"] == 1
    assert data["exported_at"]


def test_export_activities_empty_header_only():
    r = client.get("/api/export/activities", params={"format": "csv"})
    assert r.status_code == 200
    lines = r.text.lstrip("\ufeff").splitlines()
    assert len(lines) == 1 and lines[0].startswith("activity_id,")


def test_export_invalid_format_422_or_400():
    # FastAPI Literal 校验给 422
    r = client.get("/api/export/activities", params={"format": "xml"})
    assert r.status_code == 422


def test_export_daily_csv_and_days_clamped():
    for i in range(5):
        storage.upsert_daily(
            main.DB, f"2026-09-0{i + 1}",
            {"totalSteps": 8000, "restingHeartRate": 58},
            None,
        )
    r = client.get("/api/export/daily", params={"days": 999, "format": "csv"})
    assert r.status_code == 200
    assert "garmin_daily_" in r.headers["content-disposition"]
    lines = r.text.lstrip("\ufeff").splitlines()
    assert lines[0] == "date,steps,resting_hr,stress_avg,sleep_score"
    assert len(lines) == 6  # 5 行数据（999 被钳到 366，远多于 5 天存量）


def test_export_isolated_by_user():
    _act(1)
    _act(2, user_id="someone-else")
    r = client.get("/api/export/activities", params={"format": "json"})
    assert [i["activity_id"] for i in r.json()["items"]] == [1]


def test_export_activities_json_has_download_header():
    _act(1)
    r = client.get("/api/export/activities", params={"format": "json"})
    assert r.status_code == 200
    today = date.today().strftime("%Y%m%d")
    cd = r.headers["content-disposition"]
    assert "attachment" in cd and f"garmin_activities_{today}.json" in cd
