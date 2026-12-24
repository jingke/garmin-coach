"""三期：企业微信主动推送。每日恢复摘要（07:30）+ 同步失败告警（30 分钟去重）。

定时用 asyncio 循环（单进程够用），不引 APScheduler。多副本部署会重复推送，
当前 compose 单 backend 无此问题。
"""
from __future__ import annotations

import asyncio
import time
from datetime import datetime, timedelta
from pathlib import Path

from . import analysis, config, storage, wecom

ALERT_DEDUP_SECONDS = 30 * 60
_last_alert_at: float | None = None


def build_daily_text(recovery: dict | None) -> str:
    """每日恢复摘要文案；无数据给引导语。"""
    today = (recovery or {}).get("today")
    if not today:
        return "暂无数据，请先同步"
    days = (recovery or {}).get("days") or []
    last_sleep = next((d["sleep_minutes"] for d in reversed(days) if d.get("sleep_minutes")), None)
    factors = today.get("factors") or {}
    parts = [f"今日恢复评分 {today.get('recovery_score')}"]
    if factors.get("sleep") is not None:
        parts.append(f"睡眠 {factors['sleep']:.0f} 分")
    if factors.get("rhr_delta") is not None:
        parts.append(f"静息心率 {'+' if factors['rhr_delta'] > 0 else ''}{factors['rhr_delta']} vs 近7天")
    if factors.get("stress") is not None:
        parts.append(f"压力 {factors['stress']:.0f}")
    if last_sleep:
        parts.append(f"昨晚睡眠 {last_sleep} 分钟")
    if today.get("partial"):
        parts.append("(部分数据缺失)")
    return "，".join(parts)


def _load_recovery(db_path: Path) -> dict:
    owner = storage.get_meta(db_path, "wechat_openid")
    user_id = owner or config.ANON_USER
    rows = storage.list_daily(db_path, days=14, user_id=user_id, include_raw=True)
    return analysis.recovery_series(list(reversed(rows)))


def push_daily_summary(db_path: Path) -> None:
    if not config.WECOM_DAILY_PUSH or not config.WECOM_OWNER_ID:
        return
    try:
        recovery = _load_recovery(db_path)
    except Exception:
        return  # 推送是旁路能力，读库失败不影响主流程
    wecom.send_text(config.WECOM_OWNER_ID, build_daily_text(recovery))


def should_alert(last_alert_at: float | None, now: float) -> bool:
    return last_alert_at is None or now - last_alert_at > ALERT_DEDUP_SECONDS


def reset_alert_state() -> None:
    global _last_alert_at
    _last_alert_at = None


def alert_sync_failure(detail: str) -> bool:
    """同步失败告警给 owner；30 分钟内去重。返回是否实际发出。"""
    global _last_alert_at
    if not config.WECOM_OWNER_ID:
        return False
    now = time.time()
    if not should_alert(_last_alert_at, now):
        return False
    _last_alert_at = now
    try:
        wecom.send_text(config.WECOM_OWNER_ID, f"Garmin 同步失败：{detail}")
    except Exception:
        # 旁路能力：wecom 网络异常不能影响主流程的 502 响应
        return False
    return True


def _seconds_to_next_push(now: datetime) -> float:
    target = now.replace(hour=7, minute=30, second=0, microsecond=0)
    if now >= target:
        target += timedelta(days=1)
    return (target - now).total_seconds()


async def scheduler_loop(db_path: Path) -> None:
    """每 sleep 到下一个 07:30（Asia/Shanghai，进程本地时区）推一次摘要。"""
    while True:
        await asyncio.sleep(_seconds_to_next_push(datetime.now()))
        await asyncio.to_thread(push_daily_summary, db_path)
