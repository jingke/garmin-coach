"""微信登录与 API 鉴权。

- wx.login 的 code 经微信 jscode2session 接口换 openid
- 轻量 HMAC-SHA256 token（标准库实现，无 JWT 依赖），有效期 30 天
- 二期起任意 openid 均可使用；首个登录的 openid 记为 owner（企业微信通道用）
- AUTH_ENABLED=false 时全部放行
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time

import httpx
from fastapi import HTTPException, Request

from . import config, storage

WX_LOGIN_URL = "https://api.weixin.qq.com/sns/jscode2session"
PUBLIC_PATHS = {
    "/api/health",
    "/api/wechat/login",
    "/api/wechat/mp/callback",
    "/api/wecom/callback",
}
TOKEN_TTL_SECONDS = 30 * 86400

# main.py 启动时覆盖为实际 DB 路径（与 main.DB 保持一致）
DB = config.DB_PATH


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _b64url_decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def issue_token(openid: str) -> str:
    payload = _b64url(
        json.dumps({"o": openid, "e": int(time.time()) + TOKEN_TTL_SECONDS}).encode()
    )
    sig = _b64url(
        hmac.new(config.AUTH_SECRET.encode(), payload.encode(), hashlib.sha256).digest()
    )
    return f"v1.{payload}.{sig}"


def verify_token(token: str) -> str | None:
    """校验签名与有效期，返回 openid；任何不符返回 None。"""
    try:
        version, payload, sig = token.split(".")
    except ValueError:
        return None
    if version != "v1":
        return None
    expected = _b64url(
        hmac.new(config.AUTH_SECRET.encode(), payload.encode(), hashlib.sha256).digest()
    )
    if not hmac.compare_digest(expected, sig):
        return None
    try:
        data = json.loads(_b64url_decode(payload))
    except (ValueError, json.JSONDecodeError):
        return None
    if int(data.get("e", 0)) < time.time():
        return None
    return data.get("o")


def exchange_code(code: str) -> str:
    """微信 code 换 openid；未配置参数或 code 无效时抛 HTTPException。"""
    if not (config.WECHAT_APPID and config.WECHAT_SECRET):
        raise HTTPException(status_code=503, detail="后端未配置微信登录参数")
    resp = httpx.get(
        WX_LOGIN_URL,
        params={
            "appid": config.WECHAT_APPID,
            "secret": config.WECHAT_SECRET,
            "js_code": code,
            "grant_type": "authorization_code",
        },
        timeout=10,
    )
    try:
        data = resp.json()
    except ValueError:
        raise HTTPException(status_code=502, detail="微信接口响应异常")
    if "openid" not in data:
        raise HTTPException(
            status_code=400, detail=f"微信登录失败: {data.get('errmsg', '未知错误')}"
        )
    return data["openid"]


def bind_or_check_openid(db_path, openid: str) -> None:
    """记录首个 openid 为 owner（企业微信通道归属用户）；不再拒绝其他用户。"""
    if storage.get_meta(db_path, "wechat_openid") is None:
        storage.set_meta(db_path, "wechat_openid", openid)


def require_auth(request: Request) -> None:
    """app 级依赖：开关关闭或公开路径直接放行。"""
    if not config.AUTH_ENABLED or request.url.path in PUBLIC_PATHS:
        return
    header = request.headers.get("Authorization", "")
    token = header[7:].strip() if header.startswith("Bearer ") else ""
    openid = verify_token(token) if token else None
    if not openid:
        raise HTTPException(status_code=401, detail="未登录或 token 无效")


def current_user(request: Request) -> str:
    """数据路由依赖：返回当前用户 id（openid）；鉴权关闭时归匿名用户。"""
    if not config.AUTH_ENABLED:
        return config.ANON_USER
    header = request.headers.get("Authorization", "")
    token = header[7:].strip() if header.startswith("Bearer ") else ""
    openid = verify_token(token) if token else None
    if not openid:
        raise HTTPException(status_code=401, detail="未登录或 token 无效")
    return openid
