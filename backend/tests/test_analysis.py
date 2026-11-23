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
