"""导出序列化纯函数测试：CSV 表头/行/引号转义、JSON 结构、空数据。"""
import json

from app import exporting


ACT_ROWS = [
    {
        "activity_id": 1, "start_time": "2026-09-01 06:30:00", "name": "晨跑, 公园",
        "sport": "running", "distance_m": 10000.0, "duration_s": 3300.0,
        "avg_hr": 152.0, "max_hr": 178.0, "calories": 620.0,
        "rpe": 10.0, "feel": 3, "training_load": 120.0,
        "aerobic_te": 3.5, "anaerobic_te": 0.5, "te_label": "AEROBIC_BASE",
        "avg_cadence": 178.0, "elevation_gain": 45.0,
    },
    {
        "activity_id": 2, "start_time": "2026-09-03 07:00:00", "name": None,
        "sport": "cycling", "distance_m": None, "duration_s": 3600.0,
        "avg_hr": None, "max_hr": None, "calories": None,
        "rpe": None, "feel": None, "training_load": None,
        "aerobic_te": None, "anaerobic_te": None, "te_label": None,
        "avg_cadence": None, "elevation_gain": None,
    },
]

DAILY_ROWS = [
    {"date": "2026-09-01", "steps": 9000, "resting_hr": 58,
     "stress_avg": 35, "sleep_score": 78},
    {"date": "2026-09-02", "steps": None, "resting_hr": None,
     "stress_avg": None, "sleep_score": None},
]


def test_activities_csv_header_and_rows():
    text = exporting.activities_csv(ACT_ROWS)
    lines = text.splitlines()
    assert lines[0] == (
        "activity_id,start_time,name,sport,distance_m,duration_s,avg_hr,max_hr,"
        "calories,rpe,feel,training_load,aerobic_te,anaerobic_te,te_label,"
        "avg_cadence,elevation_gain"
    )
    assert len(lines) == 3
    # 含逗号的名称被引号包裹
    assert '"晨跑, 公园"' in lines[1]
    # None 序列化为空串
    assert lines[2].startswith("2,2026-09-03 07:00:00,,")


def test_daily_csv_header_and_empty_cells():
    text = exporting.daily_csv(DAILY_ROWS)
    lines = text.splitlines()
    assert lines[0] == "date,steps,resting_hr,stress_avg,sleep_score"
    assert lines[2] == "2026-09-02,,,,"


def test_csv_empty_rows_header_only():
    # CSV 标准结尾换行
    assert exporting.activities_csv([]) == (
        "activity_id,start_time,name,sport,distance_m,duration_s,avg_hr,max_hr,"
        "calories,rpe,feel,training_load,aerobic_te,anaerobic_te,te_label,"
        "avg_cadence,elevation_gain\n"
    )
    assert exporting.daily_csv([]) == "date,steps,resting_hr,stress_avg,sleep_score\n"


def test_export_payload_csv_with_bom():
    body, media_type = exporting.export_payload(
        ACT_ROWS, "activities", "csv", date_str="20260905"
    )
    assert body.startswith("\ufeff")
    assert media_type == "text/csv; charset=utf-8"
    assert body[len("\ufeff"):].splitlines()[0].startswith("activity_id,")


def test_export_payload_json_structure():
    body, media_type = exporting.export_payload(
        DAILY_ROWS, "daily", "json", date_str="20260905"
    )
    assert media_type == "application/json"
    data = json.loads(body)
    assert data["items"] == DAILY_ROWS
    assert data["exported_at"] == "20260905"


def test_export_payload_invalid_format_rejected():
    import pytest

    with pytest.raises(ValueError):
        exporting.export_payload(ACT_ROWS, "activities", "xml", date_str="x")


def test_csv_formula_injection_guard():
    rows = [dict(ACT_ROWS[0], name="=cmd|'/c calc'!A1")]
    text = exporting.activities_csv(rows)
    assert "'=cmd" in text.splitlines()[1]  # 前导 ' 中和公式


def test_export_payload_unknown_kind_raises():
    import pytest

    with pytest.raises(ValueError):
        exporting.export_payload([], "unknown", "csv", date_str="x")
