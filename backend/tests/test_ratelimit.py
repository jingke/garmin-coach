"""限流测试：登录/建议接口每 IP 每分钟 20 次，超限 429。"""
import tempfile
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app import config, main, storage

# 隔离测试 DB：用临时目录，避免污染开发数据
_tmpdir = tempfile.mkdtemp()
main.DB = Path(_tmpdir) / "test.db"
storage.init_db(main.DB)

client = TestClient(main.app)


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    """每个测试前清空限流计数与 advice 表，避免跨用例/跨文件干扰。"""
    monkeypatch.setattr("app.config.AUTH_ENABLED", False)
    main.login_limiter._hits.clear()
    main.advice_limiter._hits.clear()
    with storage.connect(main.DB) as conn:
        conn.execute("DELETE FROM advice")
    yield


def test_login_rate_limited_after_20_per_minute():
    assert config.AUTH_SECRET, "限流测试需要 .env 的 AUTH_SECRET"
    storage.set_meta(main.DB, "wechat_openid", "openid-limit-test")
    with patch("app.auth.exchange_code", return_value="openid-limit-test"):
        codes = [
            client.post("/api/wechat/login", json={"code": f"c{i}"}).status_code
            for i in range(21)
        ]
    assert codes[:20] == [200] * 20
    assert codes[20] == 429


def test_advice_rate_limited_after_20_per_minute():
    with (
        patch("app.main.coach.get_advice", return_value="建议"),
        patch("app.main.analysis.summarize", return_value={"activity_count": 1}),
        patch("app.main.storage.list_activities", return_value=[{"activity_id": 1}]),
        patch("app.main.storage.list_daily", return_value=[]),
    ):
        codes = [client.post("/api/coach/advice").status_code for _ in range(21)]
    assert codes[:20] == [200] * 20
    assert codes[20] == 429
