"""SQLite 存储层：活动和每日健康数据的落库与读取。"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

# 非训练类运动不出现在列表/统计/AI 建议里（库中仍保留原始数据）
EXCLUDED_SPORTS = ("soccer", "hiking")

SCHEMA = """
CREATE TABLE IF NOT EXISTS activities (
    activity_id INTEGER PRIMARY KEY,
    start_time  TEXT,
    name        TEXT,
    sport       TEXT,
    distance_m  REAL,
    duration_s  REAL,
    avg_hr      REAL,
    max_hr      REAL,
    calories    REAL,
    raw_json    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS daily_summaries (
    date        TEXT PRIMARY KEY,
    steps       INTEGER,
    resting_hr  INTEGER,
    stress_avg  INTEGER,
    sleep_score INTEGER,
    raw_json    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT
);

CREATE TABLE IF NOT EXISTS advice (
    date         TEXT PRIMARY KEY,
    summary_json TEXT NOT NULL,
    content      TEXT NOT NULL,
    created_at   TEXT NOT NULL,
    updated_at   TEXT  -- 覆盖时刷新；旧库由 _migrate 回填为 created_at
);
"""

# 明细字段（garminconnect get_activity / get_activity_hr_in_timezones 拉取）
ACTIVITY_DETAIL_COLUMNS = {
    "rpe": "REAL",  # directWorkoutRpe 原始值（非标准刻度），未评分为 NULL
    "feel": "INTEGER",  # directWorkoutFeel 原始值（非标准刻度）
    "training_load": "REAL",  # activityTrainingLoad
    "aerobic_te": "REAL",  # 有氧训练效应
    "anaerobic_te": "REAL",  # 无氧训练效应
    "te_label": "TEXT",  # 训练效应标签，如 AEROBIC_BASE
    "avg_cadence": "REAL",  # 平均步频（原始值，跑步通常为步/分钟）
    "elevation_gain": "REAL",
    "hr_zones_json": "TEXT",  # [{zoneNumber, secsInZone, zoneLowBoundary}]
    "detail_json": "TEXT",  # get_activity 完整原始响应
    "track_json": "TEXT",  # 简化轨迹 [[lat, lon], ...]，来自 GPX（降采样后）
}


@contextmanager
def connect(db_path: Path):
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db(db_path: Path) -> None:
    with connect(db_path) as conn:
        conn.executescript(SCHEMA)
        _migrate(conn)


def _migrate(conn: sqlite3.Connection) -> None:
    """给已存在的旧库补列（SQLite 不支持 IF NOT EXISTS，先查再 ALTER）。"""
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(activities)")}
    for name, ddl in ACTIVITY_DETAIL_COLUMNS.items():
        if name not in cols:
            conn.execute(f"ALTER TABLE activities ADD COLUMN {name} {ddl}")
    advice_cols = {r["name"] for r in conn.execute("PRAGMA table_info(advice)")}
    if "updated_at" not in advice_cols:
        conn.execute("ALTER TABLE advice ADD COLUMN updated_at TEXT")
        # 已有记录视为从未被覆盖过，回填为首次生成时间
        conn.execute("UPDATE advice SET updated_at = created_at WHERE updated_at IS NULL")


def upsert_activity(db_path: Path, activity: dict) -> None:
    """把 Garmin 原始活动 dict 规整后 upsert，原始数据保留在 raw_json。"""
    act_type = (activity.get("activityType") or {}).get("typeKey", "unknown")
    with connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO activities
                (activity_id, start_time, name, sport, distance_m,
                 duration_s, avg_hr, max_hr, calories, raw_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(activity_id) DO UPDATE SET
                start_time=excluded.start_time, name=excluded.name,
                sport=excluded.sport, distance_m=excluded.distance_m,
                duration_s=excluded.duration_s, avg_hr=excluded.avg_hr,
                max_hr=excluded.max_hr, calories=excluded.calories,
                raw_json=excluded.raw_json
            """,
            (
                activity.get("activityId"),
                activity.get("startTimeLocal"),
                activity.get("activityName"),
                act_type,
                activity.get("distance"),
                activity.get("duration"),
                activity.get("averageHR"),
                activity.get("maxHR"),
                activity.get("calories"),
                json.dumps(activity, ensure_ascii=False),
            ),
        )


def upsert_daily(db_path: Path, date: str, stats: dict, sleep: dict | None) -> None:
    raw = {"stats": stats, "sleep": sleep}
    sleep_score = None
    if sleep:
        sleep_score = ((sleep.get("dailySleepDTO") or {}).get("sleepScores") or {}).get(
            "overall", {}
        ).get("value")
    with connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO daily_summaries
                (date, steps, resting_hr, stress_avg, sleep_score, raw_json)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(date) DO UPDATE SET
                steps=excluded.steps, resting_hr=excluded.resting_hr,
                stress_avg=excluded.stress_avg, sleep_score=excluded.sleep_score,
                raw_json=excluded.raw_json
            """,
            (
                date,
                stats.get("totalSteps"),
                stats.get("restingHeartRate"),
                stats.get("averageStressLevel"),
                sleep_score,
                json.dumps(raw, ensure_ascii=False),
            ),
        )


def update_activity_details(
    db_path: Path,
    activity_id: int,
    detail: dict,
    hr_zones: list | None,
) -> None:
    """写入活动明细：训练效应、RPE、心率区间等（不覆盖列表接口已有的基础字段）。"""
    sd = detail.get("summaryDTO") or {}
    with connect(db_path) as conn:
        conn.execute(
            """
            UPDATE activities SET
                rpe = ?, feel = ?, training_load = ?,
                aerobic_te = ?, anaerobic_te = ?, te_label = ?,
                avg_cadence = ?, elevation_gain = ?,
                hr_zones_json = ?, detail_json = ?
            WHERE activity_id = ?
            """,
            (
                sd.get("directWorkoutRpe"),
                sd.get("directWorkoutFeel"),
                sd.get("activityTrainingLoad"),
                sd.get("trainingEffect"),
                sd.get("anaerobicTrainingEffect"),
                sd.get("trainingEffectLabel"),
                sd.get("averageRunCadence"),
                sd.get("elevationGain"),
                json.dumps(hr_zones, ensure_ascii=False) if hr_zones else None,
                json.dumps(detail, ensure_ascii=False),
                activity_id,
            ),
        )


def list_activities_without_details(db_path: Path, limit: int) -> list[int]:
    """取还没有明细数据的活动 id（增量回填用，按时间新→旧）。"""
    with connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT activity_id FROM activities
            WHERE detail_json IS NULL
            ORDER BY start_time DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [r["activity_id"] for r in rows]


def list_activities_without_track(db_path: Path, limit: int) -> list[int]:
    """还没有轨迹数据的活动（GPS 类活动才有轨迹，无轨迹的拉过一次后标记为空数组）。"""
    with connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT activity_id FROM activities
            WHERE track_json IS NULL
              AND sport IN ('running', 'trail_running', 'walking', 'hiking', 'cycling')
            ORDER BY start_time DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [r["activity_id"] for r in rows]


def update_activity_track(db_path: Path, activity_id: int, track: list | None) -> None:
    """track 为 None 表示该活动确实没有轨迹（如室内跑步），写空数组避免重复拉取。"""
    with connect(db_path) as conn:
        conn.execute(
            "UPDATE activities SET track_json = ? WHERE activity_id = ?",
            (json.dumps(track or [], ensure_ascii=False), activity_id),
        )


def list_activities(db_path: Path, limit: int = 50, offset: int = 0) -> list[dict]:
    placeholders = ",".join("?" * len(EXCLUDED_SPORTS))
    with connect(db_path) as conn:
        rows = conn.execute(
            f"""
            SELECT activity_id, start_time, name, sport, distance_m,
                   duration_s, avg_hr, max_hr, calories,
                   rpe, feel, training_load, aerobic_te, anaerobic_te,
                   te_label, avg_cadence, elevation_gain, hr_zones_json
            FROM activities
            WHERE sport NOT IN ({placeholders})
            ORDER BY start_time DESC LIMIT ? OFFSET ?
            """,
            (*EXCLUDED_SPORTS, limit, offset),
        ).fetchall()
    return [dict(r) for r in rows]


def get_activity(db_path: Path, activity_id: int) -> dict | None:
    """返回 {summary, hr_zones, detail}：
    summary 为列表行字段；hr_zones 为解析后区间数组；detail 优先完整明细，否则原始数据。
    """
    with connect(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM activities WHERE activity_id = ?",
            (activity_id,),
        ).fetchone()
    if not row:
        return None
    d = dict(row)
    track = json.loads(d.pop("track_json")) if d.get("track_json") else None
    zones = json.loads(d.pop("hr_zones_json")) if d.get("hr_zones_json") else None
    # 优先返回完整明细（含心率区间、训练效应等），没有则退回列表接口的原始数据
    detail = json.loads(d.pop("detail_json")) if d.get("detail_json") else json.loads(d["raw_json"])
    d.pop("raw_json", None)
    return {"summary": d, "hr_zones": zones, "track": track, "detail": detail}


def list_daily(db_path: Path, days: int = 14) -> list[dict]:
    with connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT date, steps, resting_hr, stress_avg, sleep_score
            FROM daily_summaries ORDER BY date DESC LIMIT ?
            """,
            (days,),
        ).fetchall()
    return [dict(r) for r in rows]


def set_meta(db_path: Path, key: str, value: str) -> None:
    with connect(db_path) as conn:
        conn.execute(
            "INSERT INTO meta(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )


def get_meta(db_path: Path, key: str) -> str | None:
    with connect(db_path) as conn:
        row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else None


def save_advice(db_path: Path, date: str, summary: dict, content: str) -> None:
    """按日期 upsert 一条 AI 建议（同一天覆盖旧内容，created_at 保留首次生成时间）。"""
    from datetime import datetime
    with connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO advice (date, summary_json, content, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(date) DO UPDATE SET
                summary_json = excluded.summary_json,
                content = excluded.content,
                updated_at = excluded.updated_at
            """,
            (
                date,
                json.dumps(summary, ensure_ascii=False),
                content,
                datetime.now().isoformat(),
                datetime.now().isoformat(),
            ),
        )


def get_advice(db_path: Path, date: str) -> dict | None:
    """取某天的建议，返回 {date, summary, content, created_at, updated_at} 或 None。"""
    with connect(db_path) as conn:
        row = conn.execute(
            "SELECT date, summary_json, content, created_at, updated_at FROM advice WHERE date = ?",
            (date,),
        ).fetchone()
    if not row:
        return None
    return {
        "date": row["date"],
        "summary": json.loads(row["summary_json"]),
        "content": row["content"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def list_advice_dates(db_path: Path, month: str) -> list[str]:
    """返回指定月份（YYYY-MM）有建议的日期列表，升序。"""
    with connect(db_path) as conn:
        rows = conn.execute(
            "SELECT date FROM advice WHERE date LIKE ? ORDER BY date",
            (f"{month}%",),
        ).fetchall()
    return [r["date"] for r in rows]
