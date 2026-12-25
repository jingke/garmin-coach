"""训练计划 API：生成/查询/勾选 + 配额 + 降级文本建议。"""
import json
import tempfile
from contextlib import ExitStack
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app import coach, main, storage
from app.storage import connect

_tmpdir = tempfile.mkdtemp()
main.DB = Path(_tmpdir) / "test.db"
storage.init_db(main.DB)

client = TestClient(main.app)


def _plan_items():
    today = date.today()
    return [
        {"date": (today + timedelta(days=i)).isoformat(), "type": t,
         "distance_km": d, "pace": None, "note": None}
        for i, (t, d) in enumerate([("easy", 5.0), ("rest", None), ("long", 15.0)])
    ]


def _llm_plan_text():
    return "课表：\n" + json.dumps(_plan_items(), ensure_ascii=False)


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.setattr("app.config.AUTH_ENABLED", False)
    monkeypatch.setattr("app.config.PLAN_REGEN_LIMIT_PER_DAY", 10)
    main.advice_limiter._hits.clear()
    with connect(main.DB) as conn:
        conn.execute("DELETE FROM training_plans")
        conn.execute("DELETE FROM advice")
        conn.execute("DELETE FROM meta")
    yield


def _mock_data():
    """mock 摘要与数据查询，本身即上下文管理器，可与其他 patch 串联。"""
    stack = ExitStack()
    stack.enter_context(patch("app.main.analysis.summarize", return_value={}))
    stack.enter_context(patch("app.main.storage.list_activities", return_value=[{"activity_id": 1}]))
    stack.enter_context(patch("app.main.storage.list_daily", return_value=[{"date": "2026-12-01"}]))
    return stack


def test_post_plan_success():
    with patch("app.main.coach.get_plan", return_value=_llm_plan_text()), _mock_data():
        r = client.post("/api/coach/plan")
    assert r.status_code == 200
    body = r.json()
    assert body["plan"] is not None
    assert len(body["plan"]) == 3
    assert body["plan"][0]["date"] == date.today().isoformat()
    assert body["advice"] is None
    assert body["updated_at"]


def test_post_plan_falls_back_to_text_advice():
    with patch("app.main.coach.get_plan", return_value="今天状态不错，建议轻松跑"), \
         patch("app.main.coach.get_advice", return_value="文本建议"), _mock_data():
        r = client.post("/api/coach/plan")
    assert r.status_code == 200
    body = r.json()
    assert body["plan"] is None
    assert body["advice"] == "文本建议"
    # 降级文本已存档
    saved = storage.get_advice(main.DB, date.today().isoformat(), main.config.ANON_USER)
    assert saved and saved["content"] == "文本建议"


def test_post_plan_requires_llm_and_data():
    with patch("app.main.coach.is_configured", return_value=False), _mock_data():
        r = client.post("/api/coach/plan")
    assert r.status_code == 400

    with patch("app.main.storage.list_activities", return_value=[]), \
         patch("app.main.storage.list_daily", return_value=[]):
        r = client.post("/api/coach/plan")
    assert r.status_code == 400


def test_post_plan_quota_429(monkeypatch):
    monkeypatch.setattr("app.config.PLAN_REGEN_LIMIT_PER_DAY", 1)
    with patch("app.main.coach.get_plan", return_value=_llm_plan_text()), _mock_data():
        assert client.post("/api/coach/plan").status_code == 200
        r = client.post("/api/coach/plan")
    assert r.status_code == 429


def test_get_plan_and_empty():
    storage.save_plan(main.DB, date.today().isoformat(), _plan_items(), main.config.ANON_USER)
    week = date.today().isoformat()
    r = client.get("/api/coach/plan", params={"week": week})
    assert r.status_code == 200
    assert len(r.json()["plan"]) == 3

    r = client.get("/api/coach/plan", params={"week": "2099-01-01"})
    assert r.status_code == 200
    assert r.json()["plan"] is None


def test_patch_plan_item():
    storage.save_plan(main.DB, date.today().isoformat(), _plan_items(), main.config.ANON_USER)
    today = date.today().isoformat()
    r = client.patch("/api/coach/plan/item", json={"date": today, "status": "done"})
    assert r.status_code == 200
    assert r.json()["plan"][0]["status"] == "done"

    r = client.patch("/api/coach/plan/item", json={"date": "2099-01-01", "status": "done"})
    assert r.status_code == 404

    r = client.patch("/api/coach/plan/item", json={"date": today, "status": "weird"})
    assert r.status_code == 422
