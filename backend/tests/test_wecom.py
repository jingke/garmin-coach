"""企业微信通道测试：验签、URL 验证、消息收发、应用消息请求构造。"""
import base64
import hashlib
import struct

import pytest
from fastapi.testclient import TestClient
from Crypto.Cipher import AES

from app import config, main, wecom

client = TestClient(main.app)

TOKEN = "wecom-token"
AES_KEY_B64 = base64.b64encode(bytes(range(32))).decode().rstrip("=")  # 43 字符，与官方格式一致
CORP_ID = "ww_test_corp"


def _sign(*parts):
    return hashlib.sha1("".join(sorted(parts)).encode()).hexdigest()


@pytest.fixture(autouse=True)
def _cfg(monkeypatch):
    monkeypatch.setattr(config, "WECOM_TOKEN", TOKEN)
    monkeypatch.setattr(config, "WECOM_CORP_ID", CORP_ID)
    monkeypatch.setattr(config, "WECOM_ENCODING_AES_KEY", "")
    monkeypatch.setattr(config, "AUTH_ENABLED", False)
    wecom._token_cache.update(value="", expires_at=0.0)


TEXT_XML = (
    "<xml>"
    "<ToUserName><![CDATA[ww_corp]]></ToUserName>"
    "<FromUserName><![CDATA[zhangsan]]></FromUserName>"
    "<CreateTime>1700000000</CreateTime>"
    "<MsgType><![CDATA[text]]></MsgType>"
    "<Content><![CDATA[今天跑什么]]></Content>"
    "<MsgId>456</MsgId>"
    "<AgentID>1000002</AgentID>"
    "</xml>"
)


def test_url_verify_includes_echostr():
    ts, nonce, echo = "1700000001", "n1", "echo-xyz"
    sig = _sign(TOKEN, ts, nonce, echo)
    r = client.get(
        "/api/wecom/callback",
        params={"signature": sig, "timestamp": ts, "nonce": nonce, "echostr": echo},
    )
    assert r.status_code == 200
    assert r.text == echo


def test_url_verify_rejects_bad_signature():
    r = client.get(
        "/api/wecom/callback",
        params={"signature": "bad", "timestamp": "1", "nonce": "2", "echostr": "x"},
    )
    assert r.status_code == 403


def test_text_message_roundtrip():
    ts, nonce = "1700000002", "n2"
    sig = _sign(TOKEN, ts, nonce, TEXT_XML)
    r = client.post(
        "/api/wecom/callback",
        params={"signature": sig, "timestamp": ts, "nonce": nonce},
        content=TEXT_XML.encode(),
    )
    assert r.status_code == 200
    assert "收到：今天跑什么" in r.text
    # FromUserName 是成员 UserID（非 openid），回复方向反转
    assert "<ToUserName><![CDATA[zhangsan]]></ToUserName>" in r.text


def test_bad_xml_returns_success():
    ts, nonce = "1700000003", "n3"
    sig = _sign(TOKEN, ts, nonce, "garbage")
    r = client.post(
        "/api/wecom/callback",
        params={"signature": sig, "timestamp": ts, "nonce": nonce},
        content=b"garbage",
    )
    assert r.status_code == 200
    assert r.text == "success"


class _Resp:
    def __init__(self, data):
        self._data = data

    def json(self):
        return self._data


def test_send_text_uses_message_send_api(monkeypatch):
    monkeypatch.setattr(config, "WECOM_CORP_ID", "ww_corp")
    monkeypatch.setattr(config, "WECOM_APP_SECRET", "app-secret")
    monkeypatch.setattr(config, "WECOM_AGENT_ID", "1000002")
    calls = {}

    def fake_get(url, params=None, timeout=None):
        calls["token_params"] = params
        return _Resp({"errcode": 0, "access_token": "tk", "expires_in": 7200})

    def fake_post(url, params=None, json=None, timeout=None):
        calls["send_url"] = url
        calls["send_json"] = json
        return _Resp({"errcode": 0, "errmsg": "ok"})

    monkeypatch.setattr(wecom.httpx, "get", fake_get)
    monkeypatch.setattr(wecom.httpx, "post", fake_post)

    result = wecom.send_text("zhangsan", "间歇 8x400m")
    assert result == {"errcode": 0, "errmsg": "ok"}
    assert calls["token_params"] == {"corpid": "ww_corp", "corpsecret": "app-secret"}
    assert "message/send" in calls["send_url"]
    body = calls["send_json"]
    assert body["touser"] == "zhangsan"
    assert body["agentid"] == 1000002
    assert body["msgtype"] == "text"
    assert body["text"]["content"] == "间歇 8x400m"


def test_send_text_fails_without_config(monkeypatch):
    monkeypatch.setattr(config, "WECOM_AGENT_ID", "")
    monkeypatch.setattr(config, "WECOM_APP_SECRET", "")
    with pytest.raises(RuntimeError, match="未配置"):
        wecom.send_text("zhangsan", "hi")


# ---- 加密模式（配置了 EncodingAESKey）----


def _encrypt(plaintext: str) -> str:
    """与官方一致的加密实现，用于构造测试 fixture。"""
    key = base64.b64decode(AES_KEY_B64 + "=")
    data = (
        b"0123456789abcdef"
        + struct.pack(">I", len(plaintext.encode()))
        + plaintext.encode()
        + CORP_ID.encode()
    )
    data += bytes([32 - len(data) % 32]) * (32 - len(data) % 32)
    return base64.b64encode(AES.new(key, AES.MODE_CBC, key[:16]).encrypt(data)).decode()


def _encrypted_fixture(monkeypatch):
    monkeypatch.setattr(config, "WECOM_ENCODING_AES_KEY", AES_KEY_B64)
    return _encrypt


def test_encrypted_url_verify(monkeypatch):
    enc = _encrypted_fixture(monkeypatch)
    echo_plain = "plain-echo-123"
    echo_enc = enc(echo_plain)
    ts, nonce = "1700000010", "en1"
    sig = _sign(TOKEN, ts, nonce, echo_enc)
    r = client.get(
        "/api/wecom/callback",
        params={"msg_signature": sig, "timestamp": ts, "nonce": nonce, "echostr": echo_enc},
    )
    assert r.status_code == 200
    assert r.text == echo_plain


def test_encrypted_message_goes_to_kf_push(monkeypatch):
    enc = _encrypted_fixture(monkeypatch)
    sent = []
    monkeypatch.setattr(config, "WECOM_AGENT_ID", "1000002")
    monkeypatch.setattr(wecom, "send_text", lambda uid, text: sent.append((uid, text)) or {"errcode": 0})

    inner = TEXT_XML
    outer = (
        "<xml>"
        "<ToUserName><![CDATA[ww_corp]]></ToUserName>"
        f"<Encrypt><![CDATA[{enc(inner)}]]></Encrypt>"
        "<AgentID><![CDATA[1000002]]></AgentID>"
        "</xml>"
    )
    ts, nonce = "1700000011", "en2"
    sig = _sign(TOKEN, ts, nonce, enc(inner))
    r = client.post(
        "/api/wecom/callback",
        params={"msg_signature": sig, "timestamp": ts, "nonce": nonce},
        content=outer.encode(),
    )
    assert r.status_code == 200
    assert r.text == "success"
    # 回复走应用消息推送，且寻址用消息自带的成员 UserID
    assert sent == [("zhangsan", "收到：今天跑什么（Agent Core 将在 S1 接入）")]


def test_encrypted_message_bad_signature_rejected(monkeypatch):
    enc = _encrypted_fixture(monkeypatch)
    outer = f"<xml><Encrypt><![CDATA[{enc(TEXT_XML)}]]></Encrypt></xml>"
    r = client.post(
        "/api/wecom/callback",
        params={"msg_signature": "bad", "timestamp": "1", "nonce": "2"},
        content=outer.encode(),
    )
    assert r.status_code == 403


def test_decrypt_rejects_wrong_receiveid(monkeypatch):
    _encrypted_fixture(monkeypatch)
    monkeypatch.setattr(config, "WECOM_CORP_ID", "ww_other")
    with pytest.raises(ValueError, match="不匹配"):
        wecom.decrypt(_encrypt("x"))
