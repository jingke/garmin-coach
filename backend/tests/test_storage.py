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


def test_list_activities_excludes_soccer_and_hiking(tmp_path):
    db = tmp_path / "t.db"
    storage.init_db(db)
    for act_id, sport in ((1, "running"), (2, "soccer"), (3, "hiking")):
        sample = _sample_activity(act_id=act_id)
        sample["activityType"] = {"typeKey": sport}
        storage.upsert_activity(db, sample)

    rows = storage.list_activities(db)
    assert [r["sport"] for r in rows] == ["running"]
    # 库中原始数据仍在
    with storage.connect(db) as conn:
        assert conn.execute("SELECT COUNT(*) FROM activities").fetchone()[0] == 3


def test_get_activity_returns_raw_json(tmp_path):
    db = tmp_path / "t.db"
    storage.init_db(db)
    storage.upsert_activity(db, _sample_activity())
    raw = storage.get_activity(db, 123)
    assert raw is not None
    assert raw["detail"]["activityName"] == "晨跑"
    assert raw["summary"]["name"] == "晨跑"
    assert raw["hr_zones"] is None
    assert storage.get_activity(db, 999) is None


def _sample_detail(rpe=4.0, feel=3, zones=None):
    return {
        "summaryDTO": {
            "directWorkoutRpe": rpe,
            "directWorkoutFeel": feel,
            "activityTrainingLoad": 120.5,
            "trainingEffect": 3.4,
            "anaerobicTrainingEffect": 0.0,
            "trainingEffectLabel": "AEROBIC_BASE",
            "averageRunCadence": 86.0,
            "elevationGain": 55.0,
        }
    }


def test_update_activity_details_and_incremental_list(tmp_path):
    db = tmp_path / "t.db"
    storage.init_db(db)
    storage.upsert_activity(db, _sample_activity(act_id=1))
    storage.upsert_activity(db, _sample_activity(act_id=2))

    zones = [{"zoneNumber": 1, "secsInZone": 600.0, "zoneLowBoundary": 100}]
    storage.update_activity_details(db, 1, _sample_detail(), zones)

    # 只有活动 2 还缺明细
    assert storage.list_activities_without_details(db, 10) == [2]

    rows = {r["activity_id"]: r for r in storage.list_activities(db)}
    assert rows[1]["rpe"] == 4.0
    assert rows[1]["training_load"] == 120.5
    assert rows[1]["te_label"] == "AEROBIC_BASE"
    assert rows[1]["hr_zones_json"] is not None
    assert rows[2]["rpe"] is None  # 未回填的保持 NULL

    # get_activity 优先返回完整明细
    detail = storage.get_activity(db, 1)
    assert detail["detail"]["summaryDTO"]["trainingEffectLabel"] == "AEROBIC_BASE"
    assert detail["hr_zones"] == zones


def test_migrate_adds_detail_columns_to_old_db(tmp_path):
    import sqlite3

    db = tmp_path / "old.db"
    conn = sqlite3.connect(db)
    conn.execute(
        """
        CREATE TABLE activities (
            activity_id INTEGER PRIMARY KEY, start_time TEXT, name TEXT,
            sport TEXT, distance_m REAL, duration_s REAL, avg_hr REAL,
            max_hr REAL, calories REAL, raw_json TEXT NOT NULL
        )
        """
    )
    conn.execute("INSERT INTO activities VALUES (1,'2026-09-01 06:30:00','x','running',1,1,1,1,1,'{}')")
    conn.commit()
    conn.close()

    storage.init_db(db)  # 应自动补列，且幂等
    storage.init_db(db)

    conn = sqlite3.connect(db)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(activities)")}
    conn.close()
    assert "rpe" in cols and "hr_zones_json" in cols and "detail_json" in cols
    # 旧数据仍在
    assert storage.list_activities(db)[0]["activity_id"] == 1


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


def test_advice_upsert_and_get(tmp_path):
    db = tmp_path / "t.db"
    storage.init_db(db)
    summary = {"activity_count": 5, "total_distance_km": 32.0}
    storage.save_advice(db, "2026-09-13", summary, "建议内容 A")
    first = storage.get_advice(db, "2026-09-13")
    # 同一天再次保存应覆盖
    storage.save_advice(db, "2026-09-13", summary, "建议内容 B")

    row = storage.get_advice(db, "2026-09-13")
    assert row is not None
    assert row["date"] == "2026-09-13"
    assert row["content"] == "建议内容 B"  # 被覆盖
    assert row["summary"] == summary
    assert row["created_at"] is not None
    assert row["created_at"] == first["created_at"]  # 首次生成时间保留
    assert row["updated_at"] is not None
    assert row["updated_at"] >= first["updated_at"]  # 覆盖时间刷新

    assert storage.get_advice(db, "2026-09-14") is None  # 不存在返回 None


def test_migrate_backfills_advice_updated_at(tmp_path):
    import sqlite3

    db = tmp_path / "old.db"
    conn = sqlite3.connect(db)
    conn.execute(
        """
        CREATE TABLE advice (
            date TEXT PRIMARY KEY, summary_json TEXT NOT NULL,
            content TEXT NOT NULL, created_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "INSERT INTO advice VALUES ('2026-09-15', '{}', 'x', '2026-09-15T08:00:00')"
    )
    conn.commit()
    conn.close()

    storage.init_db(db)  # 应补列并把旧记录回填

    row = storage.get_advice(db, "2026-09-15")
    assert row["updated_at"] == "2026-09-15T08:00:00"


def test_list_advice_dates(tmp_path):
    db = tmp_path / "t.db"
    storage.init_db(db)
    storage.save_advice(db, "2026-09-01", {}, "a")
    storage.save_advice(db, "2026-09-13", {}, "b")
    storage.save_advice(db, "2026-08-30", {}, "c")  # 不在 9 月

    dates = storage.list_advice_dates(db, "2026-09")
    assert sorted(dates) == ["2026-09-01", "2026-09-13"]


# ---- 五期：导出查询 + 教练对话 ----


def test_list_activities_all_returns_full_set_without_pagination(tmp_path):
    db = tmp_path / "t.db"
    storage.init_db(db)
    for i in range(60):  # 超过 list_activities 默认 limit
        a = _sample_activity(act_id=1000 + i, distance=5000.0)
        a["startTimeLocal"] = f"2026-09-{(i % 28) + 1:02d} 06:00:00"
        storage.upsert_activity(db, a)
    soccer = _sample_activity(act_id=9999)
    soccer["activityType"] = {"typeKey": "soccer"}
    storage.upsert_activity(db, soccer)

    rows = storage.list_activities_all(db)
    assert len(rows) == 60  # soccer 被 EXCLUDED_SPORTS 过滤，且不截断
    assert all(r["sport"] == "running" for r in rows)


def test_list_activities_all_isolated_by_user(tmp_path):
    db = tmp_path / "t.db"
    storage.init_db(db)
    storage.upsert_activity(db, _sample_activity(act_id=1), user_id="u1")
    storage.upsert_activity(db, _sample_activity(act_id=2), user_id="u2")

    assert len(storage.list_activities_all(db, user_id="u1")) == 1
    assert storage.list_activities_all(db, user_id="u1")[0]["activity_id"] == 1


def test_list_daily_range_ascending_with_days_cap(tmp_path):
    db = tmp_path / "t.db"
    storage.init_db(db)
    for i in range(10):
        storage.upsert_daily(db, f"2026-10-{i + 1:02d}", {"totalSteps": 8000 + i}, None)
    rows = storage.list_daily_range(db, days=5)
    assert len(rows) == 5  # 最新 5 天
    assert [r["date"] for r in rows] == sorted(r["date"] for r in rows)  # 升序


def test_list_daily_range_isolated_by_user(tmp_path):
    db = tmp_path / "t.db"
    storage.init_db(db)
    storage.upsert_daily(db, "2026-10-01", {"totalSteps": 1}, None, user_id="u1")
    storage.upsert_daily(db, "2026-10-01", {"totalSteps": 2}, None, user_id="u2")
    rows = storage.list_daily_range(db, days=30, user_id="u1")
    assert len(rows) == 1 and rows[0]["steps"] == 1


def test_save_and_list_chats_ascending_with_limit(tmp_path):
    db = tmp_path / "t.db"
    storage.init_db(db)
    storage.save_chat(db, "u1", "user", "为什么这周要减量？")
    storage.save_chat(db, "u1", "assistant", "因为你的静息心率连续 3 天上升。")
    storage.save_chat(db, "u1", "user", "那下周呢？")

    rows = storage.list_chats(db, "u1")
    assert [r["role"] for r in rows] == ["user", "assistant", "user"]
    assert rows[0]["content"] == "为什么这周要减量？"
    assert all(r["id"] for r in rows)

    limited = storage.list_chats(db, "u1", limit=2)
    assert len(limited) == 2
    assert limited[-1]["content"] == "那下周呢？"  # 取最近 N 条且升序


def test_chats_isolated_by_user_and_clear(tmp_path):
    db = tmp_path / "t.db"
    storage.init_db(db)
    storage.save_chat(db, "u1", "user", "a")
    storage.save_chat(db, "u2", "user", "b")

    assert len(storage.list_chats(db, "u1")) == 1

    storage.clear_chats(db, "u1")
    assert storage.list_chats(db, "u1") == []
    assert len(storage.list_chats(db, "u2")) == 1  # 他人记录不受影响


def test_coach_chats_has_user_index(tmp_path):
    db = tmp_path / "t.db"
    storage.init_db(db)
    with storage.connect(db) as conn:
        idx = {
            r["name"]
            for r in conn.execute("PRAGMA index_list('coach_chats')")
        }
    assert idx, "coach_chats 应有 user_id 索引避免全表扫描"
