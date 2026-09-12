"""analysis 层测试：周聚合、配速趋势、摘要。"""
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


def test_format_pace_edge_cases():
    assert analysis.format_pace(None) is None
    assert analysis.format_pace(0) is None
    assert analysis.format_pace(330) == "5'30\""
