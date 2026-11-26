"""微信登录与鉴权测试：token 签发/校验、登录流程、401/403、开关放行。"""
import tempfile
import time as time_mod
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app import auth, config, main, storage
from app.storage import connect

# 隔离测试 DB（与 test_advice_api 同模式）
_tmpdir = tempfile.mkdtemp()
main.DB = Path(_tmpdir) / "test.db"
auth.DB = main.DB
storage.init_db(main.DB)

client = TestClient(main.app)


class _Resp:
    def __init__(self, data):
        self._data = data

    def json(self):
        return self._data


@pytest.fixture(autouse=True)
def _setup(monkeypatch):
    monkeypatch.setattr(config, "AUTH_ENABLED", True)
    monkeypatch.setattr(config, "AUTH_SECRET", "test-secret")
    monkeypatch.setattr(config, "WECHAT_APPID", "test-appid")
    monkeypatch.setattr(config, "WECHAT_SECRET", "test-secret-wx")
    # 清空限流计数，避免跨测试文件在同一分钟内累计触发 429
    main.login_limiter._hits.clear()
    main.advice_limiter._hits.clear()
    with connect(main.DB) as conn:
        conn.execute("DELETE FROM meta WHERE key = 'wechat_openid'")
    yield


def _wx_login(openid):
    """mock 微信 jscode2session 返回指定 openid，返回上下文管理器。"""
    return patch("app.auth.httpx.get", return_value=_Resp({"openid": openid, "session_key": "k"}))


def _login(openid="openid-A"):
    with _wx_login(openid):
        r = client.post("/api/wechat/login", json={"code": "any"})
    assert r.status_code == 200
    return r.json()["token"]


def test_token_roundtrip_and_tamper():
    token = auth.issue_token("user-1")
    assert auth.verify_token(token) == "user-1"
    assert auth.verify_token(token + "x") is None
    assert auth.verify_token("garbage") is None


def test_token_expiry():
    token = auth.issue_token("user-1")
    future = time_mod.time() + auth.TOKEN_TTL_SECONDS + 10
    with patch("app.auth.time.time", return_value=future):
        assert auth.verify_token(token) is None


def test_login_binds_first_openid():
    token = _login("openid-A")
    assert auth.verify_token(token) == "openid-A"
    assert storage.get_meta(main.DB, "wechat_openid") == "openid-A"


def test_login_allows_second_openid():
    # 二期多用户：任何 openid 都可登录使用，首个 openid 仅记为 owner
    _login("openid-A")
    with _wx_login("openid-B"):
        r = client.post("/api/wechat/login", json={"code": "any"})
    assert r.status_code == 200


def test_login_invalid_code():
    with patch("app.auth.httpx.get", return_value=_Resp({"errcode": 40029, "errmsg": "invalid code"})):
        r = client.post("/api/wechat/login", json={"code": "bad"})
    assert r.status_code == 400


def test_login_unconfigured():
    with patch("app.config.WECHAT_APPID", ""):
        r = client.post("/api/wechat/login", json={"code": "any"})
    assert r.status_code == 503


def test_api_requires_token():
    assert client.get("/api/activities").status_code == 401
    assert client.get("/api/activities", headers={"Authorization": "Bearer garbage"}).status_code == 401


def test_other_openid_allowed():
    # 二期多用户：非 owner 的 openid 持有有效 token 即可访问
    token = _login("openid-A")
    storage.set_meta(main.DB, "wechat_openid", "openid-B")
    r = client.get("/api/activities", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200


def test_health_public_when_enabled():
    assert client.get("/api/health").status_code == 200


def test_auth_disabled_passes(monkeypatch):
    monkeypatch.setattr(config, "AUTH_ENABLED", False)
    assert client.get("/api/activities").status_code == 200
