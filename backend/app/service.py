"""同步逻辑：从 Garmin 拉数据落库。注意限流——每天最多同步几次。"""
from datetime import date, datetime, timedelta

from . import storage
from .garmin_client import get_client


def sync_activities(db_path, limit: int = 50) -> int:
    client = get_client()
    activities = client.get_activities(0, limit)
    for a in activities:
        storage.upsert_activity(db_path, a)
    return len(activities)


def sync_daily(db_path, days: int = 14) -> int:
    client = get_client()
    today = date.today()
    synced = 0
    for i in range(days):
        d = (today - timedelta(days=i)).isoformat()
        stats = client.get_stats(d) or {}
        try:
            sleep = client.get_sleep_data(d)
        except Exception:
            sleep = None  # 睡眠接口偶尔失败，不阻塞整体同步
        if stats:
            storage.upsert_daily(db_path, d, stats, sleep)
            synced += 1
    return synced


def sync_all(db_path, activity_limit: int = 50, daily_days: int = 14) -> dict:
    n_act = sync_activities(db_path, activity_limit)
    n_daily = sync_daily(db_path, daily_days)
    storage.set_meta(db_path, "last_sync", datetime.now().isoformat())
    return {"activities_synced": n_act, "daily_synced": n_daily}
