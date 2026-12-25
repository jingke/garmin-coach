"""训练数据分析：纯函数，输入 storage 读出的行，输出结构化摘要。

原则：硬指标（跑量、配速、心率）在这里算准，LLM 只负责解读。
"""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timedelta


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


# --- 三期：恢复度 ---

def parse_sleep_minutes(raw_json: str | None) -> int | None:
    """从 daily_summaries.raw_json 解析睡眠时长（分钟）。字段缺失返回 None。"""
    if not raw_json:
        return None
    try:
        dto = (json.loads(raw_json).get("sleep") or {}).get("dailySleepDTO") or {}
        secs = dto.get("sleepTimeSeconds")
        if secs is None:
            return None
        return int(float(secs)) // 60
    except (ValueError, TypeError, json.JSONDecodeError):
        return None


def _parse_sleep_breakdown(raw_json: str | None) -> dict | None:
    """深睡/浅睡/REM 分钟数，备用（分享卡、前端详情可用）。"""
    if not raw_json:
        return None
    try:
        dto = (json.loads(raw_json).get("sleep") or {}).get("dailySleepDTO") or {}
    except json.JSONDecodeError:
        return None
    out = {}
    for key, name in (("deepSleepSeconds", "deep"), ("lightSleepSeconds", "light"),
                      ("remSleepSeconds", "rem")):
        secs = dto.get(key)
        out[name] = int(float(secs)) // 60 if secs is not None else None
    return out if any(v is not None for v in out.values()) else None


_NEUTRAL_FACTOR = 60  # 因子缺数据时的中性分


def recovery_score(today: dict, recent: list[dict]) -> dict | None:
    """三因子加权恢复评分（0-100）：睡眠 0.5 / RHR 相对近 7 天偏移 0.3 / 压力反向 0.2。

    任一因子缺数据按中性 60 分计并标 partial；全部缺数据返回 None。
    """
    factors: dict = {}
    partial = False

    sleep = today.get("sleep_score")
    if sleep is None:
        partial = True
        factors["sleep"] = _NEUTRAL_FACTOR
    else:
        factors["sleep"] = max(0, min(100, float(sleep)))

    rhr = today.get("resting_hr")
    # 基线只取近 7 天（不含今天），与前端「vs 近7天」口径一致
    window = [d for d in recent if d.get("date") != today.get("date")][-7:]
    baseline = [d["resting_hr"] for d in window if d.get("resting_hr")]
    if rhr is None or not baseline:
        partial = True
        factors["rhr_delta"] = None
        rhr_factor = _NEUTRAL_FACTOR
    else:
        rhr_delta = round(float(rhr) - sum(baseline) / len(baseline), 1)
        factors["rhr_delta"] = rhr_delta
        # RHR 低于基线 = 恢复好给高分；高于基线线性扣分，+5 及以上 0 分
        rhr_factor = max(0.0, min(100.0, (1 - rhr_delta / 5) * 100))

    stress = today.get("stress_avg")
    if stress is None:
        partial = True
        factors["stress"] = _NEUTRAL_FACTOR
    else:
        factors["stress"] = max(0.0, min(100.0, 100 - float(stress)))

    if today.get("sleep_score") is None and rhr is None and stress is None:
        return None
    score = factors["sleep"] * 0.5 + rhr_factor * 0.3 + factors["stress"] * 0.2
    return {"recovery_score": round(score), "factors": factors, "partial": partial}


def recovery_series(daily_rows: list[dict]) -> dict:
    """逐日恢复度序列 + 今日评分。输入按日期升序（list_daily 返回倒序，调用方反转）。"""
    days = []
    for d in daily_rows:
        raw = d.get("raw_json")
        days.append({
            "date": d.get("date"),
            "resting_hr": d.get("resting_hr"),
            "sleep_score": d.get("sleep_score"),
            "sleep_minutes": parse_sleep_minutes(raw),
            "stress_avg": d.get("stress_avg"),
            "steps": d.get("steps"),
        })
    today = recovery_score(daily_rows[-1], daily_rows) if daily_rows else None
    return {"days": days, "today": today}


# --- 三期：周报 ---


def plan_completion(plan_items: list[dict], activities: list[dict]) -> dict:
    """课表完成度：计划/实际距离 + 完成率（done 数 / 非 rest 条目数）。"""
    planned_km = sum(i.get("distance_km") or 0 for i in plan_items)
    actual_km = sum(a.get("distance_m") or 0 for a in activities) / 1000
    runnable = [i for i in plan_items if i.get("type") != "rest"]
    done = [i for i in runnable if i.get("status") == "done"]
    return {
        "planned_km": round(planned_km, 2),
        "actual_km": round(actual_km, 2),
        "completion_rate": round(len(done) / len(runnable), 2) if runnable else None,
    }

def weekly_report(
    activities: list[dict], daily: list[dict], today: str | None = None,
    days: int = 7,
    plan_items: list[dict] | None = None,
) -> dict:
    """rolling 最近 7 天（含今天）+ 前一个 7 天环比，避免跨月跨年周界问题。"""
    if today is None:
        today = datetime.now().strftime("%Y-%m-%d")
    end = datetime.strptime(today, "%Y-%m-%d")
    start = end - timedelta(days=days - 1)
    prev_start = start - timedelta(days=days)

    def _in(dt_str, lo, hi):
        dt = _parse_time(dt_str)
        return dt is not None and lo <= dt.date() <= hi

    cur = [a for a in activities if _in(a.get("start_time"), start.date(), end.date())]
    prev = [a for a in activities
            if _in(a.get("start_time"), prev_start.date(), start.date() - timedelta(days=1))]
    cur_daily = [d for d in daily
                 if d.get("date") and start.strftime("%Y-%m-%d") <= d["date"] <= today]

    dist = sum(a.get("distance_m") or 0 for a in cur)
    dur = sum(a.get("duration_s") or 0 for a in cur)
    rpe = [a["rpe"] for a in cur if a.get("rpe")]
    sleep = [d["sleep_score"] for d in cur_daily if d.get("sleep_score")]
    report = {
        "week_start": start.strftime("%Y-%m-%d"),
        "days": days,
        "activity_count": len(cur),
        "distance_km": round(dist / 1000, 2),
        "duration_h": round(dur / 3600, 2),
        "pace_trend": running_pace_trend(cur),
        "avg_rpe": round(sum(rpe) / len(rpe), 1) if rpe else None,
        "avg_sleep_score": round(sum(sleep) / len(sleep), 1) if sleep else None,
        "prev_distance_km": round(sum(a.get("distance_m") or 0 for a in prev) / 1000, 2),
    }
    report["plan"] = plan_completion(plan_items, cur) if plan_items else None
    return report
