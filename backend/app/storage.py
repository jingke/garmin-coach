"""SQLite 存储层：活动和每日健康数据的落库与读取。"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from . import config

# 非训练类运动不出现在列表/统计/AI 建议里（库中仍保留原始数据）
EXCLUDED_SPORTS = ("soccer", "hiking")

SCHEMA = """
CREATE TABLE IF NOT EXISTS activities (
    activity_id INTEGER PRIMARY KEY,
    user_id     TEXT NOT NULL DEFAULT '',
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
    user_id     TEXT NOT NULL DEFAULT '',
    date        TEXT NOT NULL,
    steps       INTEGER,
    resting_hr  INTEGER,
    stress_avg  INTEGER,
    sleep_score INTEGER,
    raw_json    TEXT NOT NULL,
    PRIMARY KEY (user_id, date)
);

CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT
);

CREATE TABLE IF NOT EXISTS advice (
    user_id      TEXT NOT NULL DEFAULT '',
    date         TEXT NOT NULL,
    summary_json TEXT NOT NULL,
    content      TEXT NOT NULL,
    created_at   TEXT NOT NULL,
    updated_at   TEXT,  -- 覆盖时刷新；旧库由 _migrate 回填为 created_at
    PRIMARY KEY (user_id, date)
);

CREATE TABLE IF NOT EXISTS user_bindings (
    user_id  TEXT PRIMARY KEY,
    email    TEXT NOT NULL,
    bound_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS training_plans (
    user_id       TEXT NOT NULL DEFAULT '',
    week_start    TEXT NOT NULL,   -- 生成日（ISO 日期），计划覆盖 [week_start, week_start+7)
    plan_json     TEXT NOT NULL,   -- [{date,type,distance_km,pace,note}]
    statuses_json TEXT NOT NULL DEFAULT '{}',  -- {date: done|skipped}
    created_at    TEXT NOT NULL,
    updated_at    TEXT,
    PRIMARY KEY (user_id, week_start)
);

CREATE TABLE IF NOT EXISTS coach_chats (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    TEXT NOT NULL,
    role       TEXT NOT NULL,  -- user | assistant
    content    TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_chats_user ON coach_chats(user_id, id);
"""

# 活动列表/导出共用列（展示口径，改动需双端同步）
ACTIVITY_LIST_COLUMNS = ", ".join((
    "activity_id", "start_time", "name", "sport", "distance_m",
    "duration_s", "avg_hr", "max_hr", "calories",
    "rpe", "feel", "training_load", "aerobic_te", "anaerobic_te",
    "te_label", "avg_cadence", "elevation_gain",
))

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
        # 索引依赖迁移补出的 user_id 列，必须放在 _migrate 之后
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_activities_user"
            " ON activities(user_id, start_time DESC)"
        )


def _migrate(conn: sqlite3.Connection) -> None:
    """给已存在的旧库补列（SQLite 不支持 IF NOT EXISTS，先查再 ALTER）。"""
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(activities)")}
    for name, ddl in ACTIVITY_DETAIL_COLUMNS.items():
        if name not in cols:
            conn.execute(f"ALTER TABLE activities ADD COLUMN {name} {ddl}")
    if "user_id" not in cols:
        conn.execute("ALTER TABLE activities ADD COLUMN user_id TEXT NOT NULL DEFAULT ''")
    advice_cols = {r["name"] for r in conn.execute("PRAGMA table_info(advice)")}
    if "updated_at" not in advice_cols:
        conn.execute("ALTER TABLE advice ADD COLUMN updated_at TEXT")
        # 已有记录视为从未被覆盖过，回填为首次生成时间
        conn.execute("UPDATE advice SET updated_at = created_at WHERE updated_at IS NULL")
    _migrate_user_scope(conn)


# 旧库重建出的复合主键表结构（与 SCHEMA 保持一致）
_DAILY_NEW = """
CREATE TABLE daily_summaries_new (
    user_id TEXT NOT NULL, date TEXT NOT NULL, steps INTEGER, resting_hr INTEGER,
    stress_avg INTEGER, sleep_score INTEGER, raw_json TEXT NOT NULL,
    PRIMARY KEY (user_id, date))
"""
_ADVICE_NEW = """
CREATE TABLE advice_new (
    user_id TEXT NOT NULL, date TEXT NOT NULL, summary_json TEXT NOT NULL,
    content TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT,
    PRIMARY KEY (user_id, date))
"""


def _migrate_user_scope(conn: sqlite3.Connection) -> None:
    """二期多用户：daily/advice 重建为 (user_id, date) 复合主键，
    存量数据回填给 meta 里的 owner openid（无则匿名用户）。"""
    owner = (
        conn.execute("SELECT value FROM meta WHERE key='wechat_openid'").fetchone()
    )
    legacy_uid = owner["value"] if owner else config.ANON_USER
    conn.execute("UPDATE activities SET user_id = ? WHERE user_id = ''", (legacy_uid,))

    daily_cols = {r["name"] for r in conn.execute("PRAGMA table_info(daily_summaries)")}
    if "user_id" not in daily_cols:
        conn.execute(_DAILY_NEW)
        conn.execute(
            "INSERT INTO daily_summaries_new SELECT ?, date, steps, resting_hr, "
            "stress_avg, sleep_score, raw_json FROM daily_summaries",
            (legacy_uid,),
        )
        conn.execute("DROP TABLE daily_summaries")
        conn.execute("ALTER TABLE daily_summaries_new RENAME TO daily_summaries")

    advice_cols = {r["name"] for r in conn.execute("PRAGMA table_info(advice)")}
    if "user_id" not in advice_cols:
        conn.execute(_ADVICE_NEW)
        conn.execute(
            "INSERT INTO advice_new SELECT ?, date, summary_json, content, "
            "created_at, updated_at FROM advice",
            (legacy_uid,),
        )
        conn.execute("DROP TABLE advice")
        conn.execute("ALTER TABLE advice_new RENAME TO advice")


def upsert_activity(db_path: Path, activity: dict, user_id: str = config.ANON_USER) -> None:
    """把 Garmin 原始活动 dict 规整后 upsert，原始数据保留在 raw_json。"""
    act_type = (activity.get("activityType") or {}).get("typeKey", "unknown")
    with connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO activities
                (activity_id, user_id, start_time, name, sport, distance_m,
                 duration_s, avg_hr, max_hr, calories, raw_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(activity_id) DO UPDATE SET
                user_id=excluded.user_id, start_time=excluded.start_time,
                name=excluded.name, sport=excluded.sport,
                distance_m=excluded.distance_m, duration_s=excluded.duration_s,
                avg_hr=excluded.avg_hr, max_hr=excluded.max_hr,
                calories=excluded.calories, raw_json=excluded.raw_json
            """,
            (
                activity.get("activityId"),
                user_id,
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


def upsert_daily(
    db_path: Path, date: str, stats: dict, sleep: dict | None,
    user_id: str = config.ANON_USER,
) -> None:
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
                (user_id, date, steps, resting_hr, stress_avg, sleep_score, raw_json)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id, date) DO UPDATE SET
                steps=excluded.steps, resting_hr=excluded.resting_hr,
                stress_avg=excluded.stress_avg, sleep_score=excluded.sleep_score,
                raw_json=excluded.raw_json
            """,
            (
                user_id,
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
    user_id: str = config.ANON_USER,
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
            WHERE activity_id = ? AND user_id = ?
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
                user_id,
            ),
        )


def list_activities_without_details(
    db_path: Path, limit: int, user_id: str = config.ANON_USER
) -> list[int]:
    """取还没有明细数据的活动 id（增量回填用，按时间新→旧）。"""
    with connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT activity_id FROM activities
            WHERE detail_json IS NULL AND user_id = ?
            ORDER BY start_time DESC LIMIT ?
            """,
            (user_id, limit),
        ).fetchall()
        return [r["activity_id"] for r in rows]


def list_activities_without_track(
    db_path: Path, limit: int, user_id: str = config.ANON_USER
) -> list[int]:
    """还没有轨迹数据的活动（GPS 类活动才有轨迹，无轨迹的拉过一次后标记为空数组）。"""
    with connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT activity_id FROM activities
            WHERE track_json IS NULL AND user_id = ?
              AND sport IN ('running', 'trail_running', 'walking', 'hiking', 'cycling')
            ORDER BY start_time DESC LIMIT ?
            """,
            (user_id, limit),
        ).fetchall()
    return [r["activity_id"] for r in rows]


def update_activity_track(
    db_path: Path, activity_id: int, track: list | None,
    user_id: str = config.ANON_USER,
) -> None:
    """track 为 None 表示该活动确实没有轨迹（如室内跑步），写空数组避免重复拉取。"""
    with connect(db_path) as conn:
        conn.execute(
            "UPDATE activities SET track_json = ? WHERE activity_id = ? AND user_id = ?",
            (json.dumps(track or [], ensure_ascii=False), activity_id, user_id),
        )


def list_activities(
    db_path: Path, limit: int = 50, offset: int = 0,
    user_id: str = config.ANON_USER,
) -> list[dict]:
    placeholders = ",".join("?" * len(EXCLUDED_SPORTS))
    with connect(db_path) as conn:
        rows = conn.execute(
            f"""
            SELECT {ACTIVITY_LIST_COLUMNS}, hr_zones_json
            FROM activities
            WHERE user_id = ? AND sport NOT IN ({placeholders})
            ORDER BY start_time DESC LIMIT ? OFFSET ?
            """,
            (user_id, *EXCLUDED_SPORTS, limit, offset),
        ).fetchall()
    return [dict(r) for r in rows]


def list_activities_all(
    db_path: Path, user_id: str = config.ANON_USER,
) -> list[dict]:
    """导出用：当前用户全部活动，不截断；列与 list_activities 共用常量。"""
    placeholders = ",".join("?" * len(EXCLUDED_SPORTS))
    with connect(db_path) as conn:
        rows = conn.execute(
            f"""
            SELECT {ACTIVITY_LIST_COLUMNS}
            FROM activities
            WHERE user_id = ? AND sport NOT IN ({placeholders})
            ORDER BY start_time DESC
            """,
            (user_id, *EXCLUDED_SPORTS),
        ).fetchall()
    return [dict(r) for r in rows]


def list_daily_range(
    db_path: Path, days: int, user_id: str = config.ANON_USER,
) -> list[dict]:
    """导出用：最近 days 天日汇总，时间升序（与 list_daily 的降序相反）。"""
    days = max(1, min(days, 366))  # 非正 LIMIT 会拖出全表
    with connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT date, steps, resting_hr, stress_avg, sleep_score
            FROM daily_summaries
            WHERE user_id = ?
            ORDER BY date DESC LIMIT ?
            """,
            (user_id, days),
        ).fetchall()
    return [dict(r) for r in reversed(rows)]


def save_chat(db_path: Path, user_id: str, role: str, content: str) -> int:
    """追加一条教练对话消息，返回消息 id。"""
    from datetime import datetime

    with connect(db_path) as conn:
        cur = conn.execute(
            "INSERT INTO coach_chats(user_id, role, content, created_at)"
            " VALUES (?, ?, ?, ?)",
            (user_id, role, content, datetime.now().isoformat(timespec="seconds")),
        )
        return cur.lastrowid


def list_chats(
    db_path: Path, user_id: str, limit: int = 50,
) -> list[dict]:
    """当前用户最近 limit 条对话，时间升序返回。"""
    limit = max(1, limit)  # 非正 LIMIT 会拖出全表
    with connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT id, role, content, created_at FROM (
                SELECT id, role, content, created_at FROM coach_chats
                WHERE user_id = ? ORDER BY id DESC LIMIT ?
            ) ORDER BY id ASC
            """,
            (user_id, limit),
        ).fetchall()
    return [dict(r) for r in rows]


def clear_chats(db_path: Path, user_id: str) -> None:
    with connect(db_path) as conn:
        conn.execute("DELETE FROM coach_chats WHERE user_id = ?", (user_id,))


def get_activity(db_path: Path, activity_id: int, user_id: str = config.ANON_USER) -> dict | None:
    """返回 {summary, hr_zones, detail}：
    summary 为列表行字段；hr_zones 为解析后区间数组；detail 优先完整明细，否则原始数据。
    """
    with connect(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM activities WHERE activity_id = ? AND user_id = ?",
            (activity_id, user_id),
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


def list_daily(
    db_path: Path, days: int = 14, user_id: str = config.ANON_USER,
    include_raw: bool = False,
) -> list[dict]:
    cols = "date, steps, resting_hr, stress_avg, sleep_score"
    if include_raw:
        cols += ", raw_json"
    with connect(db_path) as conn:
        rows = conn.execute(
            f"SELECT {cols} FROM daily_summaries WHERE user_id = ? ORDER BY date DESC LIMIT ?",
            (user_id, days),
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


def save_advice(
    db_path: Path, date: str, summary: dict, content: str,
    user_id: str = config.ANON_USER,
) -> None:
    """按日期 upsert 一条 AI 建议（同一天覆盖旧内容，created_at 保留首次生成时间）。"""
    from datetime import datetime
    with connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO advice (user_id, date, summary_json, content, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id, date) DO UPDATE SET
                summary_json = excluded.summary_json,
                content = excluded.content,
                updated_at = excluded.updated_at
            """,
            (
                user_id,
                date,
                json.dumps(summary, ensure_ascii=False),
                content,
                datetime.now().isoformat(),
                datetime.now().isoformat(),
            ),
        )


def get_advice(db_path: Path, date: str, user_id: str = config.ANON_USER) -> dict | None:
    """取某天的建议，返回 {date, summary, content, created_at, updated_at} 或 None。"""
    with connect(db_path) as conn:
        row = conn.execute(
            "SELECT date, summary_json, content, created_at, updated_at"
            " FROM advice WHERE user_id = ? AND date = ?",
            (user_id, date),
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


def list_advice_dates(db_path: Path, month: str, user_id: str = config.ANON_USER) -> list[str]:
    """返回指定月份（YYYY-MM）有建议的日期列表，升序。"""
    with connect(db_path) as conn:
        rows = conn.execute(
            "SELECT date FROM advice WHERE user_id = ? AND date LIKE ? ORDER BY date",
            (user_id, f"{month}%"),
        ).fetchall()
    return [r["date"] for r in rows]


# ---- 四期：训练计划（课表） ----


def _load_plan_row(row) -> dict:
    """training_plans 行 → 展示结构，statuses 合并进条目。"""
    statuses = json.loads(row["statuses_json"] or "{}")
    plan = json.loads(row["plan_json"])
    for item in plan:
        item["status"] = statuses.get(item["date"])
    return {
        "week_start": row["week_start"],
        "plan": plan,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def save_plan(
    db_path: Path, week_start: str, plan_items: list[dict],
    user_id: str = config.ANON_USER,
) -> None:
    """按 (user_id, week_start) upsert 整份课表；已勾选状态保留不丢。"""
    from datetime import datetime
    now = datetime.now().isoformat()
    with connect(db_path) as conn:
        row = conn.execute(
            "SELECT statuses_json, created_at FROM training_plans"
            " WHERE user_id = ? AND week_start = ?",
            (user_id, week_start),
        ).fetchone()
        statuses = row["statuses_json"] if row else "{}"
        created_at = row["created_at"] if row else now
        conn.execute(
            """
            INSERT INTO training_plans
                (user_id, week_start, plan_json, statuses_json, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id, week_start) DO UPDATE SET
                plan_json = excluded.plan_json,
                statuses_json = excluded.statuses_json,
                updated_at = excluded.updated_at
            """,
            (
                user_id,
                week_start,
                json.dumps(plan_items, ensure_ascii=False),
                statuses,
                created_at,
                now,
            ),
        )


def get_plan(db_path: Path, week: str, user_id: str = config.ANON_USER) -> dict | None:
    """取覆盖指定日期的计划（week_start <= week < week_start+7 天），无则 None。"""
    from datetime import date, timedelta
    with connect(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM training_plans WHERE user_id = ? ORDER BY week_start DESC",
            (user_id,),
        ).fetchall()
    for row in rows:
        start = date.fromisoformat(row["week_start"])
        if start <= date.fromisoformat(week) < start + timedelta(days=7):
            return _load_plan_row(row)
    return None


def update_plan_status(
    db_path: Path, date: str, status: str, user_id: str = config.ANON_USER,
) -> dict | None:
    """对覆盖 date 的计划勾选条目状态；无计划或日期不在计划内返回 None。"""
    from datetime import datetime
    with connect(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM training_plans WHERE user_id = ? ORDER BY week_start DESC",
            (user_id,),
        ).fetchall()
        for row in rows:
            plan = json.loads(row["plan_json"])
            if any(i.get("date") == date for i in plan):
                statuses = json.loads(row["statuses_json"] or "{}")
                statuses[date] = status
                conn.execute(
                    "UPDATE training_plans SET statuses_json = ?, updated_at = ?"
                    " WHERE user_id = ? AND week_start = ?",
                    (
                        json.dumps(statuses, ensure_ascii=False),
                        datetime.now().isoformat(),
                        user_id,
                        row["week_start"],
                    ),
                )
                return _load_plan_row({**row, "statuses_json": json.dumps(statuses)})
    return None


# ---- 二期：Garmin 账号绑定状态（token 目录在文件系统，库里只存邮箱与状态） ----


def set_binding(db_path: Path, user_id: str, email: str) -> None:
    from datetime import datetime
    with connect(db_path) as conn:
        conn.execute(
            "INSERT INTO user_bindings(user_id, email, bound_at) VALUES(?, ?, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET email=excluded.email, "
            "bound_at=excluded.bound_at",
            (user_id, email, datetime.now().isoformat()),
        )


def get_binding(db_path: Path, user_id: str) -> dict | None:
    with connect(db_path) as conn:
        row = conn.execute(
            "SELECT email, bound_at FROM user_bindings WHERE user_id = ?",
            (user_id,),
        ).fetchone()
    return dict(row) if row else None


def delete_binding(db_path: Path, user_id: str) -> None:
    with connect(db_path) as conn:
        conn.execute("DELETE FROM user_bindings WHERE user_id = ?", (user_id,))
