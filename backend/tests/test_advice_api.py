"""advice API 测试：缓存优先、强制刷新、按日期查询、月度列表。"""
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
def _clean_advice():
    """每个测试前清空 advice 表，避免跨用例干扰。"""
    with connect(main.DB) as conn:
        conn.execute("DELETE FROM advice")
    yield


def test_advice_creates_and_caches():
    """首次调用生成并存档，第二次返回缓存不调 LLM。"""
    with patch("app.main.coach.get_advice", return_value="建议内容") as mock_llm, \
         patch("app.main.analysis.summarize", return_value={"activity_count": 1}), \
         patch("app.main.storage.list_activities", return_value=[{"activity_id": 1}]), \
         patch("app.main.storage.list_daily", return_value=[{"date": "2026-09-15"}]):
        r1 = client.post("/api/coach/advice")
        assert r1.status_code == 200
        assert r1.json()["cached"] is False
        assert r1.json()["advice"] == "建议内容"
        assert mock_llm.call_count == 1

        # 第二次：应返回缓存，LLM 不再被调用
        r2 = client.post("/api/coach/advice")
        assert r2.status_code == 200
        assert r2.json()["cached"] is True
        assert r2.json()["advice"] == "建议内容"
        assert mock_llm.call_count == 1  # 没增加


def test_advice_regenerate_overwrites():
    with patch("app.main.coach.get_advice", side_effect=["旧", "新"]) as mock_llm, \
         patch("app.main.analysis.summarize", return_value={"activity_count": 1}), \
         patch("app.main.storage.list_activities", return_value=[{"activity_id": 1}]), \
         patch("app.main.storage.list_daily", return_value=[{"date": "2026-09-15"}]):
        client.post("/api/coach/advice")  # 生成"旧"
        r = client.post("/api/coach/advice/regenerate")
        assert r.status_code == 200
        assert r.json()["cached"] is False
        assert r.json()["advice"] == "新"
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
