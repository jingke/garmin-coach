"""SQLite 存储层：活动和每日健康数据的落库与读取。"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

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
"""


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


def list_activities(db_path: Path, limit: int = 50, offset: int = 0) -> list[dict]:
    with connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT activity_id, start_time, name, sport, distance_m,
                   duration_s, avg_hr, max_hr, calories
            FROM activities ORDER BY start_time DESC LIMIT ? OFFSET ?
            """,
            (limit, offset),
        ).fetchall()
    return [dict(r) for r in rows]


def get_activity(db_path: Path, activity_id: int) -> dict | None:
    with connect(db_path) as conn:
        row = conn.execute(
            "SELECT raw_json FROM activities WHERE activity_id = ?", (activity_id,)
        ).fetchone()
    return json.loads(row["raw_json"]) if row else None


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
