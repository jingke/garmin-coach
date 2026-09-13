"""同步逻辑：从 Garmin 拉数据落库。注意限流——每天最多同步几次。"""
import logging
from datetime import date, datetime, timedelta

from . import storage
from .garmin_client import get_client

logger = logging.getLogger(__name__)


def sync_activities(db_path, client=None, limit: int = 50) -> int:
    """client 不传则自建（单独调用时用；sync_all 会传共享 client）。"""
    client = client or get_client()
    activities = client.get_activities(0, limit)
    for a in activities:
        storage.upsert_activity(db_path, a)
    return len(activities)


def sync_activity_details(db_path, client=None, limit: int = 50) -> dict:
    """增量回填活动明细（训练效应/RPE/心率区间）。

    每个活动需要 2 次 API 调用（详情 + 心率区间），所以只补缺失的，
    单次同步最多补 limit 个，避免触发 Garmin 限流。单条失败不阻塞整体。
    """
    client = client or get_client()
    ids = storage.list_activities_without_details(db_path, limit)
    synced, failed = 0, 0
    for aid in ids:
        try:
            detail = client.get_activity(aid)
            try:
                hr_zones = client.get_activity_hr_in_timezones(aid) or None
            except Exception:
                hr_zones = None  # 心率区间接口对部分活动类型不可用，不阻塞
            storage.update_activity_details(db_path, aid, detail, hr_zones)
            synced += 1
        except Exception as e:
            logger.warning("活动 %s 明细拉取失败: %s", aid, e)
            failed += 1
    return {"details_synced": synced, "details_failed": failed}


def sync_daily(db_path, client=None, days: int = 14) -> int:
    client = client or get_client()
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
    # 整个同步共用同一个 client，只登录/恢复一次 token
    client = get_client()
    n_act = sync_activities(db_path, client, activity_limit)
    n_detail = sync_activity_details(db_path, client, activity_limit)
    n_daily = sync_daily(db_path, client, daily_days)
    storage.set_meta(db_path, "last_sync", datetime.now().isoformat())
    return {"activities_synced": n_act, "daily_synced": n_daily, **n_detail}
