"""advice API 测试：总是重新生成、按日期覆盖、按日期查询、月度列表。"""
import tempfile
from datetime import date
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app import main, storage
from app.storage import connect

# 隔离测试 DB：用临时目录，避免污染开发数据
_tmpdir = tempfile.mkdtemp()
main.DB = Path(_tmpdir) / "test.db"
storage.init_db(main.DB)

client = TestClient(main.app)


@pytest.fixture(autouse=True)
def _clean_advice(monkeypatch):
    """每个测试前清空 advice 表，避免跨用例干扰。"""
    # 这些用例未走登录流程，固定关闭鉴权，避免受本地 .env 的 AUTH_ENABLED 影响
    monkeypatch.setattr("app.config.AUTH_ENABLED", False)
    main.login_limiter._hits.clear()
    main.advice_limiter._hits.clear()
    with connect(main.DB) as conn:
        conn.execute("DELETE FROM advice")
    yield


def test_advice_always_regenerates_and_overwrites():
    """每次调用都走 LLM 生成新建议；当天已有存档则覆盖。"""
    with patch("app.main.coach.get_advice", side_effect=["建议 v1", "建议 v2"]) as mock_llm, \
         patch("app.main.analysis.summarize", return_value={"activity_count": 1}), \
         patch("app.main.storage.list_activities", return_value=[{"activity_id": 1}]), \
         patch("app.main.storage.list_daily", return_value=[{"date": "2026-09-15"}]):
        r1 = client.post("/api/coach/advice")
        assert r1.status_code == 200
        assert r1.json()["advice"] == "建议 v1"
        assert r1.json()["updated_at"]
        assert mock_llm.call_count == 1

        # 第二次：仍调 LLM 生成新内容并覆盖当天存档
        r2 = client.post("/api/coach/advice")
        assert r2.status_code == 200
        assert r2.json()["advice"] == "建议 v2"
        assert mock_llm.call_count == 2


def test_get_advice_by_date_404():
    r = client.get("/api/coach/advice", params={"date": "2099-01-01"})
    assert r.status_code == 404


def test_get_advice_by_date():
    with patch("app.main.coach.get_advice", return_value="X"), \
         patch("app.main.analysis.summarize", return_value={}), \
         patch("app.main.storage.list_activities", return_value=[{"activity_id": 1}]), \
         patch("app.main.storage.list_daily", return_value=[{"date": "2026-09-15"}]):
        client.post("/api/coach/advice")  # 存档今天
        today = date.today().isoformat()
        r = client.get("/api/coach/advice", params={"date": today})
        assert r.status_code == 200
        assert r.json()["advice"] == "X"
        assert r.json()["updated_at"]


def test_calendar_dates():
    with patch("app.main.coach.get_advice", return_value="X"), \
         patch("app.main.analysis.summarize", return_value={}), \
         patch("app.main.storage.list_activities", return_value=[{"activity_id": 1}]), \
         patch("app.main.storage.list_daily", return_value=[{"date": "2026-09-15"}]):
        client.post("/api/coach/advice")  # 存档今天
        today = date.today().isoformat()
        month = today[:7]
        r = client.get("/api/coach/advice/calendar", params={"month": month})
        assert r.status_code == 200
        assert today in r.json()["dates"]
