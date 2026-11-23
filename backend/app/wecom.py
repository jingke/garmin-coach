"""企业微信自建应用消息通道适配器。

相对公众号通道的核心优势：应用消息可主动推送，无 48h 窗口限制。
前提：用户是自建应用所属企业的成员，并开启「在微信中接收企业消息」（微信插件）。
S0 验证范围：回调 URL 验证、消息收发、应用消息推送。
"""
from __future__ import annotations

import base64
import hashlib
import struct
import time

import httpx
from Crypto.Cipher import AES

from . import config
from .wechat_mp import build_text_reply, parse_message

TOKEN_API = "https://qyapi.weixin.qq.com/cgi-bin/gettoken"
SEND_API = "https://qyapi.weixin.qq.com/cgi-bin/message/send"

_token_cache = {"value": "", "expires_at": 0.0}


def _aes_key() -> bytes:
    if not config.WECOM_ENCODING_AES_KEY:
        raise RuntimeError("未配置 EncodingAESKey")
    # 43 字符的 EncodingAESKey 末尾补一个 = 后 base64 解码，得到 32 字节 AES key
    return base64.b64decode(config.WECOM_ENCODING_AES_KEY + "=")


def decrypt(encrypted_b64: str, check_receiveid: bool = True) -> str:
    """企业微信 AES-256-CBC 解密。结构：random(16) + msg_len(4字节网络序) + msg + receiveid。
    receiveid 必须等于 CorpID（URL 验证的 echostr 除外）。"""
    key = _aes_key()
    plain = AES.new(key, AES.MODE_CBC, key[:16]).decrypt(base64.b64decode(encrypted_b64))
    plain = plain[: -plain[-1]]  # PKCS7 去填充（块长 32）
    msg_len = struct.unpack(">I", plain[16:20])[0]
    msg = plain[20 : 20 + msg_len]
    receive_id = plain[20 + msg_len :]
    if check_receiveid and receive_id.decode("utf-8") != config.WECOM_CORP_ID:
        raise ValueError("receiveid 与 CorpID 不匹配")
    return msg.decode("utf-8")


def check_callback_signature(signature: str, timestamp: str, nonce: str, body: str = "") -> bool:
    """企业微信回调验签（明文模式）：token/timestamp/nonce（GET 再加 echostr）排序拼接 SHA1。
    明文 POST 验签是否含消息体以官方文档为准，真机联调若 403 先核对此处。"""
    if not config.WECOM_TOKEN:
        return False
    parts = [config.WECOM_TOKEN, timestamp, nonce]
    if body:
        parts.append(body)
    expect = hashlib.sha1("".join(sorted(parts)).encode("utf-8")).hexdigest()
    return expect == signature


def get_access_token() -> str:
    now = time.time()
    if _token_cache["value"] and now < _token_cache["expires_at"]:
        return _token_cache["value"]
    if not (config.WECOM_CORP_ID and config.WECOM_APP_SECRET):
        raise RuntimeError("未配置企业微信 CorpID/Secret")
    resp = httpx.get(
        TOKEN_API,
        params={"corpid": config.WECOM_CORP_ID, "corpsecret": config.WECOM_APP_SECRET},
        timeout=10,
    )
    data = resp.json()
    if data.get("errcode", 0) != 0 or "access_token" not in data:
        raise RuntimeError(f"获取 access_token 失败: {data.get('errmsg', '未知错误')}")
    _token_cache["value"] = data["access_token"]
    _token_cache["expires_at"] = now + int(data.get("expires_in", 7200)) - 300
    return _token_cache["value"]


def send_text(user_id: str, content: str) -> dict:
    """应用消息：主动推送给成员（企业微信 App 或微信插件内的微信会话），无窗口限制。"""
    if not config.WECOM_APP_SECRET and not config.WECOM_AGENT_ID:
        raise RuntimeError("未配置企业微信应用")
    token = get_access_token()
    resp = httpx.post(
        SEND_API,
        params={"access_token": token},
        json={
            "touser": user_id,
            "msgtype": "text",
            "agentid": int(config.WECOM_AGENT_ID),
            "text": {"content": content},
        },
        timeout=10,
    )
    return resp.json()


def handle_message(msg: dict) -> str | None:
    """S0 占位回复；S1 接入 Agent Core 后替换为真实实现。

    返回 None 表示不回复（回 success 防止重试）。事件（enter_agent 等）、
    图片等非文本消息一律静默忽略，避免给会话刷无关提示。
    """
    if msg.get("MsgType") != "text":
        return None
    content = (msg.get("Content") or "").strip()
    if not content:
        return ""
    return f"收到：{content}（Agent Core 将在 S1 接入）"
