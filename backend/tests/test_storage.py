"""storage 层测试：upsert 幂等、字段规整、列表查询。"""
import json

from app import storage


def _sample_activity(act_id=123, distance=10000.0):
    return {
        "activityId": act_id,
        "activityName": "晨跑",
        "startTimeLocal": "2026-09-01 06:30:00",
        "activityType": {"typeKey": "running"},
        "distance": distance,
        "duration": 3300.0,
        "averageHR": 152.0,
        "maxHR": 178.0,
        "calories": 620.0,
    }


def test_upsert_and_list_activity(tmp_path):
    db = tmp_path / "t.db"
    storage.init_db(db)
    storage.upsert_activity(db, _sample_activity())
    # 重复 upsert 同 id 不应产生重复行，且字段被更新
    updated = _sample_activity()
    updated["distance"] = 12000.0
    storage.upsert_activity(db, updated)

    rows = storage.list_activities(db)
    assert len(rows) == 1
    assert rows[0]["activity_id"] == 123
    assert rows[0]["sport"] == "running"
    assert rows[0]["distance_m"] == 12000.0


def test_get_activity_returns_raw_json(tmp_path):
    db = tmp_path / "t.db"
    storage.init_db(db)
    storage.upsert_activity(db, _sample_activity())
    raw = storage.get_activity(db, 123)
    assert raw is not None
    assert raw["activityName"] == "晨跑"
    assert storage.get_activity(db, 999) is None


def test_upsert_daily_and_meta(tmp_path):
    db = tmp_path / "t.db"
    storage.init_db(db)
    stats = {"totalSteps": 9876, "restingHeartRate": 52, "averageStressLevel": 30}
    sleep = {"dailySleepDTO": {"sleepScores": {"overall": {"value": 85}}}}
    storage.upsert_daily(db, "2026-09-01", stats, sleep)
    storage.upsert_daily(db, "2026-09-01", stats, None)  # 覆盖

    rows = storage.list_daily(db)
    assert len(rows) == 1
    assert rows[0]["steps"] == 9876
    assert rows[0]["sleep_score"] is None  # 被第二次 upsert 覆盖

    storage.set_meta(db, "last_sync", "2026-09-07T10:00:00")
    assert storage.get_meta(db, "last_sync") == "2026-09-07T10:00:00"
