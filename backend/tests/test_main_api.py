"""main.py 接口测试：周趋势、活动详情新响应形状。"""
import json
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import main, storage

# 隔离测试 DB：用临时目录，避免污染开发数据
_tmpdir = tempfile.mkdtemp()
main.DB = Path(_tmpdir) / "test.db"
storage.init_db(main.DB)

client = TestClient(main.app)


@pytest.fixture(autouse=True)
def _clean_and_disable_auth(monkeypatch):
    monkeypatch.setattr("app.config.AUTH_ENABLED", False)
    with storage.connect(main.DB) as conn:
        conn.execute("DELETE FROM activities")
    yield


def test_weekly_trend_returns_tail_weeks_and_zones():
    acts = [
        {"start_time": "2026-09-01 07:00:00", "distance_m": 10000, "duration_s": 3000,
         "sport": "running",
         "hr_zones_json": json.dumps([{"zoneNumber": n, "secsInZone": 1800} for n in range(1, 6)])},
        {"start_time": "2026-09-08 07:00:00", "distance_m": 8000, "duration_s": 2400,
         "sport": "running", "hr_zones_json": None},
    ]
    with patch_list(acts):
        r = client.get("/api/analysis/weekly-trend?weeks=1")
    assert r.status_code == 200
    body = r.json()
    # weeks=1 只留最近一周；zones 只含有区间数据的周（W37 无区间数据被跳过）
    assert [w["week"] for w in body["weeks"]] == ["2026-W37"]
    assert [z["week"] for z in body["zones"]] == ["2026-W36"]
    assert body["weeks"][0]["distance_km"] == 8.0
    assert body["zones"][0]["minutes"]["Z1"] == 30.0


def test_weekly_trend_empty():
    with patch_list([]):
        r = client.get("/api/analysis/weekly-trend")
    assert r.status_code == 200
    assert r.json() == {"weeks": [], "zones": []}


def test_activity_detail_new_shape():
    storage.upsert_activity(
        main.DB,
        {
            "activityId": 9001,
            "startTimeLocal": "2026-09-05 07:00:00",
            "activityName": "晨跑",
            "activityType": {"typeKey": "running"},
            "distance": 10000.0,
            "duration": 3000.0,
        },
    )
    zones = [{"zoneNumber": 2, "secsInZone": 1800.0}]
    storage.update_activity_details(main.DB, 9001, {"foo": 1}, zones)
    r = client.get("/api/activities/9001")
    assert r.status_code == 200
    body = r.json()
    assert body["summary"]["activity_id"] == 9001
    assert body["summary"]["name"] == "晨跑"
    assert body["hr_zones"] == zones
    assert body["detail"] == {"foo": 1}


def test_activity_detail_fallback_raw_json():
    storage.upsert_activity(
        main.DB,
        {
            "activityId": 9002,
            "startTimeLocal": "2026-09-06 07:00:00",
            "activityName": "只有原始数据",
            "activityType": {"typeKey": "running"},
            "distance": 5000.0,
            "duration": 1500.0,
        },
    )
    r = client.get("/api/activities/9002")
    assert r.status_code == 200
    body = r.json()
    assert body["summary"]["activity_id"] == 9002
    assert body["hr_zones"] is None
    assert "activityName" in body["detail"]


class patch_list:
    """patch storage.list_activities 的便捷写法（支持 with 语句）。"""

    def __init__(self, acts):
        self._patcher = pytest.importorskip("unittest.mock").patch(
            "app.main.storage.list_activities", return_value=acts
        )

    def __enter__(self):
        return self._patcher.start()

    def __exit__(self, *exc):
        self._patcher.stop()
        return False
