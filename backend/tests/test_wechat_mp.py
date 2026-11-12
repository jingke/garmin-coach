"""公众号通道测试：验签、URL 验证、消息解析与被动回复、客服消息请求构造。"""
import hashlib

import pytest
from fastapi.testclient import TestClient

from app import config, main, wechat_mp

client = TestClient(main.app)

MP_TOKEN = "mp-token"


def _sign(timestamp="1700000000", nonce="abc"):
    raw = "".join(sorted([MP_TOKEN, timestamp, nonce]))
    return hashlib.sha1(raw.encode()).hexdigest(), timestamp, nonce


@pytest.fixture(autouse=True)
def _cfg(monkeypatch):
    monkeypatch.setattr(config, "WECHAT_MP_TOKEN", MP_TOKEN)
    monkeypatch.setattr(config, "AUTH_ENABLED", False)
    wechat_mp._token_cache.update(value="", expires_at=0.0)


TEXT_XML = (
    "<xml>"
    "<ToUserName><![CDATA[gh_test]]></ToUserName>"
    "<FromUserName><![CDATA[oUser123]]></FromUserName>"
    "<CreateTime>1700000000</CreateTime>"
    "<MsgType><![CDATA[text]]></MsgType>"
    "<Content><![CDATA[今天跑什么]]></Content>"
    "<MsgId>123</MsgId>"
    "</xml>"
)


def test_url_verify_returns_echostr():
    sig, ts, nonce = _sign()
    r = client.get(
        "/api/wechat/mp/callback",
        params={"signature": sig, "timestamp": ts, "nonce": nonce, "echostr": "hello-echo"},
    )
    assert r.status_code == 200
    assert r.text == "hello-echo"


def test_url_verify_rejects_bad_signature():
    r = client.get(
        "/api/wechat/mp/callback",
        params={"signature": "bad", "timestamp": "1", "nonce": "2", "echostr": "x"},
    )
    assert r.status_code == 403


def test_text_message_roundtrip():
    sig, ts, nonce = _sign()
    r = client.post(
        "/api/wechat/mp/callback",
        params={"signature": sig, "timestamp": ts, "nonce": nonce},
        content=TEXT_XML.encode(),
    )
    assert r.status_code == 200
    assert "收到：今天跑什么" in r.text
    # 回复方向反转：ToUserName 必须是发件人 openid
    assert "<ToUserName><![CDATA[oUser123]]></ToUserName>" in r.text


def test_bad_xml_returns_success():
    sig, ts, nonce = _sign()
    r = client.post(
        "/api/wechat/mp/callback",
        params={"signature": sig, "timestamp": ts, "nonce": nonce},
        content=b"not-xml",
    )
    assert r.status_code == 200
    assert r.text == "success"


def test_callback_requires_auth_when_enabled(monkeypatch):
    monkeypatch.setattr(config, "AUTH_ENABLED", True)
    sig, ts, nonce = _sign()
    r = client.post(
        "/api/wechat/mp/callback",
        params={"signature": sig, "timestamp": ts, "nonce": nonce},
        content=TEXT_XML.encode(),
    )
    assert r.status_code == 200  # 白名单路径，微信服务器不带业务 token


class _Resp:
    def __init__(self, data):
        self._data = data

    def json(self):
        return self._data


def test_send_text_uses_kf_api(monkeypatch):
    monkeypatch.setattr(config, "WECHAT_MP_APPID", "mp-appid")
    monkeypatch.setattr(config, "WECHAT_MP_SECRET", "mp-secret")
    calls = {}

    def fake_get(url, params=None, timeout=None):
        calls["token_url"] = url
        return _Resp({"access_token": "tk", "expires_in": 7200})

    def fake_post(url, params=None, json=None, timeout=None):
        calls["kf_url"] = url
        calls["kf_params"] = params
        calls["kf_json"] = json
        return _Resp({"errcode": 0})

    monkeypatch.setattr(wechat_mp.httpx, "get", fake_get)
    monkeypatch.setattr(wechat_mp.httpx, "post", fake_post)

    result = wechat_mp.send_text("oUser123", "你好")
    assert result == {"errcode": 0}
    assert calls["token_url"] == wechat_mp.TOKEN_API
    assert "message/custom/send" in calls["kf_url"]
    assert calls["kf_params"]["access_token"] == "tk"
    assert calls["kf_json"]["touser"] == "oUser123"
    assert calls["kf_json"]["text"]["content"] == "你好"


def test_send_text_fails_without_config(monkeypatch):
    monkeypatch.setattr(config, "WECHAT_MP_APPID", "")
    monkeypatch.setattr(config, "WECHAT_MP_SECRET", "")
    with pytest.raises(RuntimeError, match="未配置"):
        wechat_mp.send_text("oUser123", "你好")


def test_token_is_cached(monkeypatch):
    monkeypatch.setattr(config, "WECHAT_MP_APPID", "mp-appid")
    monkeypatch.setattr(config, "WECHAT_MP_SECRET", "mp-secret")
    n = {"count": 0}

    def fake_get(url, params=None, timeout=None):
        n["count"] += 1
        return _Resp({"access_token": "tk", "expires_in": 7200})

    monkeypatch.setattr(wechat_mp.httpx, "get", fake_get)
    assert wechat_mp.get_access_token() == "tk"
    assert wechat_mp.get_access_token() == "tk"
    assert n["count"] == 1
