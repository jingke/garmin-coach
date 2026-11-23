"""训练数据分析：纯函数，输入 storage 读出的行，输出结构化摘要。

原则：硬指标（跑量、配速、心率）在这里算准，LLM 只负责解读。
"""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime


def _parse_time(ts: str | None) -> datetime | None:
    if not ts:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(ts, fmt)
        except ValueError:
            continue
    return None


def format_pace(seconds_per_km: float | None) -> str | None:
    """秒/公里 -> '5\'23"/km' 格式。"""
    if not seconds_per_km or seconds_per_km <= 0:
        return None
    m, s = divmod(int(round(seconds_per_km)), 60)
    return f"{m}'{s:02d}\""


def weekly_volume(activities: list[dict]) -> list[dict]:
    """按 ISO 周聚合跑量/时长/次数，返回最近 N 周（升序）。"""
    weeks: dict[str, dict] = defaultdict(
        lambda: {"distance_km": 0.0, "duration_min": 0.0, "count": 0}
    )
    for a in activities:
        dt = _parse_time(a.get("start_time"))
        if not dt:
            continue
        year, week, _ = dt.isocalendar()
        key = f"{year}-W{week:02d}"
        w = weeks[key]
        w["distance_km"] += (a.get("distance_m") or 0) / 1000
        w["duration_min"] += (a.get("duration_s") or 0) / 60
        w["count"] += 1
    return [
        {
            "week": k,
            "distance_km": round(v["distance_km"], 2),
            "duration_min": round(v["duration_min"], 1),
            "count": v["count"],
        }
        for k, v in sorted(weeks.items())
    ]


def running_pace_trend(activities: list[dict]) -> list[dict]:
    """跑步类活动的平均配速趋势（按周），用于观察进步/疲劳。"""
    runs = [a for a in activities if a.get("sport") in ("running", "trail_running")]
    weeks: dict[str, list[float]] = defaultdict(list)
    for a in runs:
        dt = _parse_time(a.get("start_time"))
        dist, dur = a.get("distance_m"), a.get("duration_s")
        if not dt or not dist or not dur:
            continue
        pace = dur / (dist / 1000)  # 秒/公里
        if 120 < pace < 900:  # 过滤明显异常（2'~15'/km 之外）
            year, week, _ = dt.isocalendar()
            weeks[f"{year}-W{week:02d}"].append(pace)
    return [
        {
            "week": k,
            "avg_pace": format_pace(sum(v) / len(v)),
            "runs": len(v),
        }
        for k, v in sorted(weeks.items())
    ]


def summarize(activities: list[dict], daily: list[dict]) -> dict:
    """生成给前端展示 / 给 LLM 解读用的总摘要。"""
    total_dist = sum(a.get("distance_m") or 0 for a in activities)
    total_dur = sum(a.get("duration_s") or 0 for a in activities)
    by_sport: dict[str, int] = defaultdict(int)
    for a in activities:
        by_sport[a.get("sport") or "unknown"] += 1

    recent_daily = [d for d in daily if d.get("resting_hr")]
    avg_rhr = (
        round(sum(d["resting_hr"] for d in recent_daily) / len(recent_daily), 1)
        if recent_daily
        else None
    )
    recent_sleep = [d for d in daily if d.get("sleep_score")]
    avg_sleep = (
        round(sum(d["sleep_score"] for d in recent_sleep) / len(recent_sleep), 1)
        if recent_sleep
        else None
    )

    runs_with_rpe = [a["rpe"] for a in activities if a.get("rpe")]
    avg_rpe = (
        round(sum(runs_with_rpe) / len(runs_with_rpe), 1) if runs_with_rpe else None
    )

    return {
        "activity_count": len(activities),
        "total_distance_km": round(total_dist / 1000, 2),
        "total_duration_h": round(total_dur / 3600, 2),
        "by_sport": dict(by_sport),
        "weekly_volume": weekly_volume(activities),
        "pace_trend": running_pace_trend(activities),
        "avg_resting_hr": avg_rhr,
        "avg_sleep_score": avg_sleep,
        "hr_zone_distribution": hr_zone_distribution(activities),
        "avg_rpe": avg_rpe,
    }


def hr_zone_distribution(activities: list[dict]) -> dict | None:
    """跑步类活动的心率区间时间合计（分钟）与占比，用于评估强度分布。

    数据来自 Garmin 按用户心率区间设置统计的 secsInZone；无区间数据时返回 None。
    """
    zone_secs: dict[int, float] = defaultdict(float)
    for a in activities:
        if a.get("sport") not in ("running", "trail_running"):
            continue
        raw = a.get("hr_zones_json")
        if not raw:
            continue
        for z in json.loads(raw):
            zone_secs[z["zoneNumber"]] += z.get("secsInZone") or 0.0
    total = sum(zone_secs.values())
    if total <= 0:
        return None
    return {
        "total_min": round(total / 60, 1),
        "minutes": {f"Z{n}": round(zone_secs.get(n, 0.0) / 60, 1) for n in range(1, 6)},
        "pct": {f"Z{n}": round(zone_secs.get(n, 0.0) / total * 100, 1) for n in range(1, 6)},
    }


def weekly_zone_distribution(activities: list[dict], weeks: int = 4) -> list[dict]:
    """按 ISO 周聚合跑步心率区间分钟数/占比，返回最近 weeks 周（升序）。

    无区间数据的活动跳过；任何一周都没有数据时返回空列表。
    """
    zone_secs: dict[str, dict[int, float]] = defaultdict(lambda: defaultdict(float))
    for a in activities:
        if a.get("sport") not in ("running", "trail_running"):
            continue
        raw = a.get("hr_zones_json")
        if not raw:
            continue
        dt = _parse_time(a.get("start_time"))
        if not dt:
            continue
        year, week, _ = dt.isocalendar()
        key = f"{year}-W{week:02d}"
        for z in json.loads(raw):
            zone_secs[key][z["zoneNumber"]] += z.get("secsInZone") or 0.0
    out = []
    for key in sorted(zone_secs)[-weeks:]:
        secs = zone_secs[key]
        total = sum(secs.values())
        out.append(
            {
                "week": key,
                "minutes": {f"Z{n}": round(secs.get(n, 0.0) / 60, 1) for n in range(1, 6)},
                "pct": (
                    {f"Z{n}": round(secs.get(n, 0.0) / total * 100, 1) for n in range(1, 6)}
                    if total > 0
                    else {f"Z{n}": 0.0 for n in range(1, 6)}
                ),
            }
        )
    return out
