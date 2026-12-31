"""main.py 接口测试：周趋势、活动详情新响应形状。"""
import json
import tempfile
from datetime import date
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


# --- 三期：恢复度 / 周报 ---

def _daily_row(day, rhr=50, sleep=80, stress=30, raw=None):
    row = {"date": f"2026-12-{day:02d}", "steps": 8000, "resting_hr": rhr,
           "stress_avg": stress, "sleep_score": sleep}
    if raw is not None:
        row["raw_json"] = raw
    return row


def test_recovery_endpoint_returns_series_and_today():
    raw = json.dumps({"sleep": {"dailySleepDTO": {"sleepTimeSeconds": 24000}}})
    with pytest.importorskip("unittest.mock").patch(
        "app.main.storage.list_daily",
        return_value=[_daily_row(23, rhr=48), _daily_row(22, rhr=50, raw=raw)],  # list_daily 返回倒序
    ) as m:
        r = client.get("/api/analysis/recovery")
    assert r.status_code == 200
    body = r.json()
    assert len(body["days"]) == 2
    assert body["days"][0]["date"] == "2026-12-22"
    assert body["days"][0]["sleep_minutes"] == 400
    assert body["today"]["factors"]["rhr_delta"] == -2  # 今天(12-23)RHR 48 vs 基线 50
    m.assert_called_once()
    assert m.call_args.kwargs["include_raw"] is True


def test_recovery_endpoint_empty():
    with pytest.importorskip("unittest.mock").patch(
        "app.main.storage.list_daily", return_value=[]
    ):
        r = client.get("/api/analysis/recovery")
    assert r.status_code == 200
    assert r.json() == {"days": [], "today": None}


def test_weekly_report_endpoint():
    # 用真实当天日期：该接口按 date.today() rolling 7 天，写死日期会过期
    today = date.today().strftime("%Y-%m-%d")
    acts = [
        {"start_time": f"{today} 07:00:00", "distance_m": 10000, "duration_s": 3300,
         "sport": "running", "rpe": 12.0},
    ]
    daily = [{"date": today, "steps": 8000, "resting_hr": 50,
              "stress_avg": 30, "sleep_score": 80}]
    with patch_list(acts), pytest.importorskip("unittest.mock").patch(
        "app.main.storage.list_daily",
        return_value=daily,
    ):
        r = client.get("/api/analysis/weekly-report")
    assert r.status_code == 200
    body = r.json()
    assert body["days"] == 7
    assert body["distance_km"] == 10.0
    assert body["activity_count"] == 1
    assert body["avg_rpe"] == 12.0


def test_weekly_report_endpoint_empty():
    with patch_list([]), pytest.importorskip("unittest.mock").patch(
        "app.main.storage.list_daily", return_value=[]
    ):
        r = client.get("/api/analysis/weekly-report")
    assert r.status_code == 200
    assert r.json()["activity_count"] == 0


def test_sync_failure_triggers_alert():
    """502 分支要调 push.alert_sync_failure（mock 后只验证接线，不真发消息）。"""
    boom = Exception("boom")
    with pytest.importorskip("unittest.mock").patch(
        "app.main.garmin_client.get_client", return_value=object()
    ), pytest.importorskip("unittest.mock").patch(
        "app.main.service.sync_all", side_effect=boom
    ), pytest.importorskip("unittest.mock").patch(
        "app.main.push.alert_sync_failure"
    ) as alert:
        r = client.post("/api/sync")
    assert r.status_code == 502
    alert.assert_called_once()
