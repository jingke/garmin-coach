"""微信公众号（订阅号）消息通道适配器。

S0 验证范围：回调验签、消息解析、被动回复、客服消息发送。
未认证订阅号的客服消息权限未知，需真实账号验证——见 docs/spike 结论。
"""
from __future__ import annotations

import hashlib
import time
import xml.etree.ElementTree as ET

import httpx

from . import config

TOKEN_API = "https://api.weixin.qq.com/cgi-bin/token"
KF_API = "https://api.weixin.qq.com/cgi-bin/message/custom/send"

_token_cache = {"value": "", "expires_at": 0.0}


def check_signature(signature: str, timestamp: str, nonce: str) -> bool:
    """微信回调 URL 验签：token/timestamp/nonce 排序后 SHA1。"""
    if not config.WECHAT_MP_TOKEN:
        return False
    raw = "".join(sorted([config.WECHAT_MP_TOKEN, timestamp, nonce]))
    expect = hashlib.sha1(raw.encode("utf-8")).hexdigest()
    return expect == signature


def parse_message(body: bytes) -> dict:
    root = ET.fromstring(body)
    return {child.tag: (child.text or "") for child in root}


def build_text_reply(to_user: str, from_user: str, content: str) -> str:
    return (
        "<xml>"
        f"<ToUserName><![CDATA[{to_user}]]></ToUserName>"
        f"<FromUserName><![CDATA[{from_user}]]></FromUserName>"
        f"<CreateTime>{int(time.time())}</CreateTime>"
        "<MsgType><![CDATA[text]]></MsgType>"
        f"<Content><![CDATA[{content}]]></Content>"
        "</xml>"
    )


def get_access_token() -> str:
    """带缓存的公众号 access_token；未配置或微信报错时抛异常。"""
    now = time.time()
    if _token_cache["value"] and now < _token_cache["expires_at"]:
        return _token_cache["value"]
    if not (config.WECHAT_MP_APPID and config.WECHAT_MP_SECRET):
        raise RuntimeError("未配置公众号 AppID/Secret")
    resp = httpx.get(
        TOKEN_API,
        params={
            "grant_type": "client_credential",
            "appid": config.WECHAT_MP_APPID,
            "secret": config.WECHAT_MP_SECRET,
        },
        timeout=10,
    )
    data = resp.json()
    if "access_token" not in data:
        raise RuntimeError(f"获取 access_token 失败: {data.get('errmsg', '未知错误')}")
    _token_cache["value"] = data["access_token"]
    _token_cache["expires_at"] = now + int(data.get("expires_in", 7200)) - 300
    return _token_cache["value"]


def send_text(openid: str, content: str) -> dict:
    """客服消息（48h 窗口）。未认证订阅号预计无此权限，S0 待真实账号验证。"""
    token = get_access_token()
    resp = httpx.post(
        KF_API,
        params={"access_token": token},
        json={"touser": openid, "msgtype": "text", "text": {"content": content}},
        timeout=10,
    )
    return resp.json()


def handle_message(msg: dict) -> str | None:
    """S0 占位回复；S1 接入 Agent Core 后替换为真实实现。

    返回 None 表示不回复（回 success 防止微信重试）。
    """
    if msg.get("MsgType") != "text":
        return None
    content = (msg.get("Content") or "").strip()
    if not content:
        return ""
    return f"收到：{content}（Agent Core 将在 S1 接入）"
