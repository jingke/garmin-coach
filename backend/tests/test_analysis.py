"""analysis 层测试：周聚合、配速趋势、摘要。"""
import json

from app import analysis


def _act(day, dist_m, dur_s, sport="running"):
    return {
        "start_time": f"2026-09-{day:02d} 07:00:00",
        "distance_m": dist_m,
        "duration_s": dur_s,
        "sport": sport,
    }


def test_weekly_volume_groups_by_iso_week():
    # 2026-09-01 是周二，09-01~09-06 属同一周，09-07 起是下一周
    acts = [_act(1, 10000, 3000), _act(3, 5000, 1500), _act(8, 8000, 2400)]
    weeks = analysis.weekly_volume(acts)
    assert len(weeks) == 2
    assert weeks[0]["distance_km"] == 15.0
    assert weeks[0]["count"] == 2
    assert weeks[1]["count"] == 1


# --- 四期：计划完成度 ---

def _plan_item(day, type="easy", dist=5.0, status=None):
    return {"date": f"2026-09-{day:02d}", "type": type,
            "distance_km": dist, "pace": None, "note": None, "status": status}


def test_plan_completion_basic():
    items = [_plan_item(1, "easy", 5, "done"), _plan_item(2, "rest", None), _plan_item(3, "long", 15)]
    res = analysis.plan_completion(items, [_act(1, 4000, 1200), _act(3, 16000, 5400)])
    assert res["planned_km"] == 20.0
    assert res["actual_km"] == 20.0
    assert res["completion_rate"] == 0.5   # 非 rest 2 条，done 1 条


def test_plan_completion_all_skipped_or_no_runnable():
    items = [_plan_item(1, "easy", 5, "skipped"), _plan_item(2, "rest", None, "skipped")]
    res = analysis.plan_completion(items, [])
    assert res["completion_rate"] == 0.0

    only_rest = [_plan_item(1, "rest"), _plan_item(2, "rest")]
    res = analysis.plan_completion(only_rest, [])
    assert res["completion_rate"] is None  # 无可完成条目


def test_plan_completion_cross_month_boundary():
    # 计划跨月（09-30 ~ 10-01），活动窗口也跨月
    items = [_plan_item(30, "easy", 5, "done"),
             {"date": "2026-10-01", "type": "long", "distance_km": 10,
              "pace": None, "note": None, "status": "done"}]
    acts = [_act(30, 5000, 1500),
            {"start_time": "2026-10-01 07:00:00", "distance_m": 10000,
             "duration_s": 3600, "sport": "running"}]
    res = analysis.plan_completion(items, acts)
    assert res["planned_km"] == 15.0
    assert res["actual_km"] == 15.0
    assert res["completion_rate"] == 1.0


def test_weekly_report_includes_plan():
    acts = [_act(4, 5000, 1500), _act(5, 10000, 3300)]
    daily = []
    items = [_plan_item(4, "easy", 5, "done"), _plan_item(5, "tempo", 10)]
    report = analysis.weekly_report(acts, daily, today="2026-09-06", plan_items=items)
    assert report["plan"]["planned_km"] == 15.0
    assert report["plan"]["actual_km"] == 15.0
    assert report["plan"]["completion_rate"] == 0.5


def test_weekly_report_plan_none_without_items():
    report = analysis.weekly_report([], [], today="2026-09-06")
    assert report["plan"] is None


def test_pace_trend_filters_outliers_and_formats():
    acts = [
        _act(1, 10000, 3300),          # 5'30"/km，有效
        _act(2, 10000, 60),            # 6 秒/公里，明显异常应被过滤
        _act(3, 10000, 3000, "cycling"),  # 非跑步不参与配速
    ]
    trend = analysis.running_pace_trend(acts)
    assert len(trend) == 1
    assert trend[0]["runs"] == 1
    assert trend[0]["avg_pace"] == "5'30\""


def _act_zones(day, zones, sport="running"):
    return {
        "start_time": f"2026-09-{day:02d} 07:00:00",
        "distance_m": 10000,
        "duration_s": 3000,
        "sport": sport,
        "hr_zones_json": json.dumps(zones),
    }


ZONES_HALF = [{"zoneNumber": n, "secsInZone": 1800} for n in range(1, 6)]


def test_weekly_zone_distribution_groups_by_iso_week():
    # 09-01~09-06 同一周两次跑步，09-08 下一周一次
    acts = [
        _act_zones(1, ZONES_HALF),
        _act_zones(3, ZONES_HALF),
        _act_zones(8, ZONES_HALF),
        _act_zones(2, ZONES_HALF, "soccer"),  # 非跑步不参与
        {**_act_zones(4, None), "hr_zones_json": None},  # 无区间数据不报错
    ]
    zones = analysis.weekly_zone_distribution(acts, weeks=4)
    assert [z["week"] for z in zones] == ["2026-W36", "2026-W37"]
    # 第一周两次各 30 分钟/区，Z1 为 60.0 分钟、占比 20%
    assert zones[0]["minutes"]["Z1"] == 60.0
    assert zones[0]["pct"]["Z1"] == 20.0
    # 固定输出 Z1~Z5 五档
    assert set(zones[0]["minutes"]) == {"Z1", "Z2", "Z3", "Z4", "Z5"}


def test_weekly_zone_distribution_empty_and_trim():
    assert analysis.weekly_zone_distribution([], weeks=4) == []
    # 只有一周有区间数据时也只返回那一周
    assert len(analysis.weekly_zone_distribution([_act_zones(8, ZONES_HALF)], weeks=4)) == 1


def test_summarize_aggregates_totals():
    acts = [_act(1, 10000, 3300), _act(2, 5000, 1800, "cycling")]
    daily = [
        {"date": "2026-09-01", "resting_hr": 50, "sleep_score": 80},
        {"date": "2026-09-02", "resting_hr": 54, "sleep_score": 90},
    ]
    s = analysis.summarize(acts, daily)
    assert s["activity_count"] == 2
    assert s["total_distance_km"] == 15.0
    assert s["by_sport"] == {"running": 1, "cycling": 1}
    assert s["avg_resting_hr"] == 52.0
    assert s["avg_sleep_score"] == 85.0


def test_hr_zone_distribution_sums_run_zones_only():
    zones_long = json.dumps(
        [
            {"zoneNumber": 1, "secsInZone": 1200.0, "zoneLowBoundary": 100},
            {"zoneNumber": 2, "secsInZone": 1800.0, "zoneLowBoundary": 130},
        ]
    )
    zones_short = json.dumps([{"zoneNumber": 1, "secsInZone": 300.0, "zoneLowBoundary": 100}])
    acts = [
        {**_act(1, 5000, 1500), "sport": "running", "hr_zones_json": zones_long},
        {**_act(2, 5000, 1500), "sport": "running", "hr_zones_json": zones_short},
        {**_act(3, 20000, 3000), "sport": "cycling", "hr_zones_json": zones_long},
        {**_act(4, 5000, 1500), "sport": "running", "hr_zones_json": None},
    ]
    dist = analysis.hr_zone_distribution(acts)
    assert dist["total_min"] == 55.0  # (1200+1800+300)/60，骑行不计入
    assert dist["minutes"] == {"Z1": 25.0, "Z2": 30.0, "Z3": 0.0, "Z4": 0.0, "Z5": 0.0}
    assert dist["pct"]["Z2"] == round(1800 / 3300 * 100, 1)
    assert analysis.hr_zone_distribution([_act(1, 1000, 300)]) is None


def test_summarize_includes_rpe_and_zones():
    acts = [
        {**_act(1, 10000, 3300), "rpe": 3.0,
         "hr_zones_json": json.dumps([{"zoneNumber": 2, "secsInZone": 3300.0}])},
        {**_act(2, 8000, 2700), "rpe": 5.0, "hr_zones_json": None},
    ]
    s = analysis.summarize(acts, [])
    assert s["avg_rpe"] == 4.0
    assert s["hr_zone_distribution"]["minutes"]["Z2"] == 55.0


def test_format_pace_edge_cases():
    assert analysis.format_pace(None) is None
    assert analysis.format_pace(0) is None
    assert analysis.format_pace(330) == "5'30\""


# --- 三期：恢复度 ---

def _daily(day, rhr=50, sleep=80, stress=30, raw=None):
    d = {
        "date": f"2026-12-{day:02d}",
        "resting_hr": rhr,
        "sleep_score": sleep,
        "stress_avg": stress,
        "steps": 8000,
    }
    if raw is not None:
        d["raw_json"] = raw
    return d


def _sleep_raw(total_s=24000, deep_s=7200, light_s=14400, rem_s=2400):
    return json.dumps({
        "stats": {},
        "sleep": {"dailySleepDTO": {
            "sleepTimeSeconds": total_s,
            "deepSleepSeconds": deep_s,
            "lightSleepSeconds": light_s,
            "remSleepSeconds": rem_s,
        }},
    })


def test_parse_sleep_minutes_normal_and_tolerant():
    assert analysis.parse_sleep_minutes(_sleep_raw(total_s=24000)) == 400
    # 字符串数字也要能吃（Garmin 原始字段可能是字符串）
    raw = json.dumps({"sleep": {"dailySleepDTO": {"sleepTimeSeconds": "16200"}}})
    assert analysis.parse_sleep_minutes(raw) == 270
    assert analysis.parse_sleep_minutes(None) is None
    assert analysis.parse_sleep_minutes("") is None
    assert analysis.parse_sleep_minutes("{}") is None
    assert analysis.parse_sleep_minutes('{"sleep": {}}') is None


def test_recovery_series_days_fields_and_score():
    days = [
        _daily(22, rhr=50, sleep=80, stress=30, raw=_sleep_raw(total_s=24000)),
        _daily(23, rhr=48, sleep=90, stress=20, raw=_sleep_raw(total_s=27000)),
    ]
    r = analysis.recovery_series(days)
    assert r["days"][0]["date"] == "2026-12-22"  # 输入即按日期升序，原样保留
    assert r["days"][1]["date"] == "2026-12-23"
    assert r["days"][1]["sleep_minutes"] == 450
    assert r["days"][1]["resting_hr"] == 48
    # 评分：睡眠 90*0.5 + RHR(48 vs 均值50, delta=-2 -> 满分)*0.3 + 压力(100-20)*0.2 = 91
    assert r["today"]["recovery_score"] == 91
    assert r["today"]["factors"]["rhr_delta"] == -2
    assert r["today"]["partial"] is False


def test_recovery_series_partial_factors_use_neutral():
    days = [_daily(23, rhr=None, sleep=90, stress=None, raw=None)]
    r = analysis.recovery_series(days)
    today = r["today"]
    assert today["partial"] is True
    # 只有睡眠真实分：90*0.5 + 60*0.3 + 60*0.2 = 75
    assert today["recovery_score"] == 75
    assert r["days"][0]["sleep_minutes"] is None
    assert r["days"][0]["resting_hr"] is None


def test_recovery_series_empty_and_no_today():
    assert analysis.recovery_series([]) == {"days": [], "today": None}
    # 有历史但「最新一天」无任何因子数据 → today 为 null，days 仍返回
    r = analysis.recovery_series([_daily(23, rhr=None, sleep=None, stress=None)])
    assert r["today"] is None
    assert len(r["days"]) == 1


def test_recovery_score_baseline_uses_last_7_days_only():
    # 12-14~12-16 的旧数据 RHR=100，若混入基线会把均值拉高
    days = [_daily(d, rhr=100) for d in (14, 15, 16)]
    days += [_daily(d, rhr=60) for d in range(17, 23)]
    today = _daily(23, rhr=66, sleep=80, stress=30)
    r = analysis.recovery_series(days + [today])
    # 基线 = 近 7 天(12-16~12-22) 均值 (100+60*6)/7≈65.7 → delta ≈ +0.3
    assert r["today"]["factors"]["rhr_delta"] == 0.3


# --- 三期：周报 ---

def test_weekly_report_current_and_prev():
    acts = [
        {"start_time": "2026-12-23 07:00:00", "distance_m": 10000, "duration_s": 3300,
         "sport": "running", "rpe": 12.0},
        {"start_time": "2026-12-24 07:00:00", "distance_m": 5000, "duration_s": 1800,
         "sport": "running", "rpe": 15.0},
        {"start_time": "2026-12-17 07:00:00", "distance_m": 8000, "duration_s": 2500,
         "sport": "running", "rpe": None},
    ]
    daily = [_daily(23, sleep=80), _daily(24, sleep=90), _daily(17, sleep=70)]
    r = analysis.weekly_report(acts, daily, today="2026-12-24")
    assert r["days"] == 7
    assert r["distance_km"] == 15.0
    assert r["duration_h"] == round(5100 / 3600, 2)
    assert r["activity_count"] == 2
    assert r["avg_rpe"] == 13.5
    assert r["avg_sleep_score"] == 85.0
    assert r["prev_distance_km"] == 8.0
    assert r["pace_trend"] == [{"week": "2026-W52", "avg_pace": "5'45\"", "runs": 2}]


def test_weekly_report_no_data():
    r = analysis.weekly_report([], [], today="2026-12-24")
    assert r["activity_count"] == 0
    assert r["distance_km"] == 0
    assert r["avg_rpe"] is None
    assert r["avg_sleep_score"] is None
    assert r["pace_trend"] == []
