"""训练计划（课表）：coach 解析/校验纯函数 + storage CRUD。"""
import json

from app import coach, storage

TODAY = "2026-12-25"


def _item(date, type="easy", distance_km=5.0, pace=None, note=None):
    return {"date": date, "type": type, "distance_km": distance_km, "pace": pace, "note": note}


# ---- coach.parse_plan ----

def test_parse_plan_valid():
    text = (
        "这是本周课表：\n"
        + json.dumps(
            [
                _item("2026-12-25", "easy", 5),
                _item("2026-12-26", "rest", None),
                _item("2026-12-27", "long", 15, "6:00-6:30/km", "周末长距离"),
            ],
            ensure_ascii=False,
        )
        + "\n祝你训练愉快"
    )
    items = coach.parse_plan(text, TODAY)
    assert items is not None
    assert [i["type"] for i in items] == ["easy", "rest", "long"]
    assert items[1]["distance_km"] is None  # rest 无距离
    assert items[2]["pace"] == "6:00-6:30/km"


def test_parse_plan_missing_distance_tolerated():
    items = coach.parse_plan(json.dumps([_item("2026-12-25", "easy", None)]), TODAY)
    assert items is not None
    assert items[0]["distance_km"] is None


def test_parse_plan_type_case_normalized():
    items = coach.parse_plan(json.dumps([{"date": "2026-12-25", "type": "LONG"}]), TODAY)
    assert items is not None
    assert items[0]["type"] == "long"


def test_parse_plan_rejects_out_of_range_date():
    items = coach.parse_plan(json.dumps([_item("2027-01-01")]), TODAY)
    assert items is None


def test_parse_plan_rejects_bad_type_and_bad_json():
    assert coach.parse_plan(json.dumps([{"date": "2026-12-25", "type": "yoga"}]), TODAY) is None
    assert coach.parse_plan("今天建议慢跑", TODAY) is None
    assert coach.parse_plan("[not json]", TODAY) is None
    assert coach.parse_plan('{"a": 1}', TODAY) is None  # 对象而非数组


# ---- storage.training_plans ----

def _save_three(db):
    items = [_item("2026-12-25", "easy", 5), _item("2026-12-26", "rest"), _item("2026-12-27", "long", 15)]
    storage.save_plan(db, TODAY, items, "u1")
    return items


def test_save_and_get_plan(tmp_path):
    db = tmp_path / "t.db"
    storage.init_db(db)
    _save_three(db)

    row = storage.get_plan(db, "2026-12-26", "u1")  # 区间内任意一天都命中
    assert row is not None
    assert row["week_start"] == TODAY
    assert len(row["plan"]) == 3
    assert all(i.get("status") is None for i in row["plan"])

    assert storage.get_plan(db, "2027-01-01", "u1") is None  # 超出 7 天窗口


def test_plan_user_isolation(tmp_path):
    db = tmp_path / "t.db"
    storage.init_db(db)
    _save_three(db)
    assert storage.get_plan(db, "2026-12-25", "u2") is None


def test_update_plan_status_and_keep_on_regen(tmp_path):
    db = tmp_path / "t.db"
    storage.init_db(db)
    _save_three(db)

    row = storage.update_plan_status(db, "2026-12-25", "done", "u1")
    assert row is not None
    assert row["plan"][0]["status"] == "done"

    # 重新生成覆盖课表后，已勾选状态保留
    storage.save_plan(db, TODAY, [
        _item("2026-12-25", "tempo", 8), _item("2026-12-26", "rest"),
    ], "u1")
    row = storage.get_plan(db, TODAY, "u1")
    assert row["plan"][0]["status"] == "done"

    # 计划外日期返回 None
    assert storage.update_plan_status(db, "2027-06-01", "done", "u1") is None
