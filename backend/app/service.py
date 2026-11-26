"""同步逻辑：从 Garmin 拉数据落库。注意限流——每天最多同步几次。"""
import io
import logging
import time
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta

from . import storage
from .garmin_client import get_client

logger = logging.getLogger(__name__)

# 轨迹降采样上限：地图折线显示 600 个点足够
TRACK_MAX_POINTS = 600

# 指数退避重试参数：最多重试 2 次（共 3 次尝试），基数 2s
RETRY_ATTEMPTS = 3
RETRY_BASE_DELAY = 2.0


def is_network_error(e: Exception) -> bool:
    """仅网络/传输层异常（SSL、超时、断连、DNS）可重试；业务异常不重试。

    requests 的 RequestException 与内建 OSError 系（SSLError/TimeoutError/
    ConnectionError 均为 OSError 子类）覆盖 garminconnect 用到的两种 HTTP 栈。
    """
    import requests

    return isinstance(e, (requests.exceptions.RequestException, OSError))


def _with_retry(fn):
    """网络类异常最多重试 2 次，指数退避；其余异常与非网络异常立即抛出。"""
    for i in range(RETRY_ATTEMPTS):
        try:
            return fn()
        except Exception as e:
            if i == RETRY_ATTEMPTS - 1 or not is_network_error(e):
                raise
            delay = RETRY_BASE_DELAY * (2 ** i)
            logger.warning("Garmin 拉取网络异常，%.0fs 后重试(%d/2): %s", delay, i + 1, e)
            time.sleep(delay)


def sync_activities(
    db_path, client=None, limit: int = 50, user_id: str = storage.config.ANON_USER
) -> int:
    """client 不传则自建（单独调用时用；sync_all 会传共享 client）。"""
    client = client or get_client()
    activities = client.get_activities(0, limit)
    for a in activities:
        storage.upsert_activity(db_path, a, user_id)
    return len(activities)


def sync_activity_details(
    db_path, client=None, limit: int = 50, user_id: str = storage.config.ANON_USER
) -> dict:
    """增量回填活动明细（训练效应/RPE/心率区间）。

    每个活动需要 2 次 API 调用（详情 + 心率区间），所以只补缺失的，
    单次同步最多补 limit 个，避免触发 Garmin 限流。单条失败不阻塞整体。
    """
    client = client or get_client()
    ids = storage.list_activities_without_details(db_path, limit, user_id)
    synced, failed = 0, 0
    for aid in ids:
        try:
            detail = client.get_activity(aid)
            try:
                hr_zones = client.get_activity_hr_in_timezones(aid) or None
            except Exception:
                hr_zones = None  # 心率区间接口对部分活动类型不可用，不阻塞
            storage.update_activity_details(db_path, aid, detail, hr_zones, user_id)
            synced += 1
        except Exception as e:
            logger.warning("活动 %s 明细拉取失败: %s", aid, e)
            failed += 1
    return {"details_synced": synced, "details_failed": failed}


def sync_daily(
    db_path, client=None, days: int = 14, user_id: str = storage.config.ANON_USER
) -> int:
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
            storage.upsert_daily(db_path, d, stats, sleep, user_id)
            synced += 1
    return synced


def parse_gpx_points(gpx_bytes: bytes, max_points: int = TRACK_MAX_POINTS) -> list[list[float]]:
    """GPX -> [[lat, lon], ...]，按 max_points 均匀降采样（地图折线不需要全部点）。

    命名空间不敏感（Garmin GPX 用 1/1，也有 1/0 的）。无轨迹点返回空列表。
    """
    root = ET.parse(io.BytesIO(gpx_bytes)).getroot()
    pts = [
        [round(float(el.attrib["lat"]), 6), round(float(el.attrib["lon"]), 6)]
        for el in root.iter()
        if el.tag.rsplit("}", 1)[-1] == "trkpt" and "lat" in el.attrib and "lon" in el.attrib
    ]
    if len(pts) <= max_points:
        return pts
    stride = -(-len(pts) // max_points)  # ceil
    return pts[::stride]


def sync_activity_tracks(
    db_path, client=None, limit: int = 50, user_id: str = storage.config.ANON_USER
) -> dict:
    """增量回填轨迹（GPX）。室内/无 GPS 活动返回空 GPX，写空数组标记已处理。

    单条失败不阻塞整体（与明细回填同一套容错）。
    """
    client = client or get_client()
    ids = storage.list_activities_without_track(db_path, limit, user_id)
    synced, failed = 0, 0
    for aid in ids:
        try:
            gpx = client.download_activity(str(aid), client.ActivityDownloadFormat.GPX)
            storage.update_activity_track(db_path, aid, parse_gpx_points(gpx), user_id)
            synced += 1
        except Exception as e:
            logger.warning("活动 %s 轨迹拉取失败: %s", aid, e)
            failed += 1
    return {"tracks_synced": synced, "tracks_failed": failed}


def sync_all(
    db_path, activity_limit: int = 50, daily_days: int = 14, client=None,
    user_id: str = storage.config.ANON_USER,
) -> dict:
    # 整个同步共用同一个 client，只登录/恢复一次 token（client 由调用方按用户建好传入）
    client = client or get_client(user_id)
    # 各子步骤独立重试：失败的那步重跑，已成功的不重复拉取
    n_act = _with_retry(lambda: sync_activities(db_path, client, activity_limit, user_id))
    n_detail = _with_retry(lambda: sync_activity_details(db_path, client, activity_limit, user_id))
    n_track = sync_activity_tracks(db_path, client, activity_limit, user_id)
    n_daily = _with_retry(lambda: sync_daily(db_path, client, daily_days, user_id))
    storage.set_meta(db_path, "last_sync", datetime.now().isoformat())
    return {"activities_synced": n_act, "daily_synced": n_daily, **n_detail, **n_track}
