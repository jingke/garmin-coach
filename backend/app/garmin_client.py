"""Garmin Connect 客户端：登录（带 token 缓存）与数据拉取。

garminconnect 0.3.x 自带 token 缓存：login(tokenstore) 能恢复就恢复，
否则完整登录并自动把 token 写回 tokenstore，避免频繁触发风控。
中国区账号需 is_cn=True。二期起 token 按用户分目录：<root>/<openid>。
"""
import re
import types
from pathlib import Path

from garminconnect import Garmin
from garminconnect import client as gc_client

from . import config


class NotBoundError(RuntimeError):
    """当前用户还没有绑定 Garmin 账号（无可用 token）。"""


def user_token_dir(user_id: str) -> Path:
    safe = re.sub(r"[^A-Za-z0-9_-]", "_", user_id)
    return config.GARMIN_TOKENS_ROOT / safe


def _has_tokens(path: Path) -> bool:
    return path.is_dir() and any(path.glob("*.json"))


def resolve_token_dir(user_id: str, allow_legacy: bool = False) -> Path:
    """优先按用户目录；allow_legacy 时老部署的单用户目录作兜底（升级免重登）。
    兜底只能给 owner/匿名本地用户，否则会把管理员数据同步给未绑定用户。"""
    user_dir = user_token_dir(user_id)
    if _has_tokens(user_dir):
        return user_dir
    if allow_legacy and _has_tokens(config.GARMIN_TOKEN_DIR):
        return config.GARMIN_TOKEN_DIR
    raise NotBoundError("尚未绑定 Garmin 账号")


def _patch_cn_endpoints() -> None:
    """中国区登录修复：garminconnect 0.3.x 的 DI token 交换硬编码了
    diauth.garmin.com，国内网络不可达（SSL 被重置/超时）；中国区有独立镜像
    diauth.garmin.cn（已验证在线）。注意 mobile.integration.garmin.cn 不存在，
    JWT_WEB 兜底不可用，DI 交换必须成功。
    """
    gc_client.DI_TOKEN_URL = "https://diauth.garmin.cn/di-oauth2-service/oauth/token"


def _build_client(email: str | None = None, password: str | None = None) -> Garmin:
    if config.GARMIN_IS_CN:
        _patch_cn_endpoints()
    client = Garmin(email=email, password=password, is_cn=config.GARMIN_IS_CN)
    # 中国区：移动登录策略依赖不存在的 mobile.integration.garmin.cn，
    # 只会白等超时，直接跳过（仅剩的门户策略走 connect.garmin.cn，可正常建立会话）
    if config.GARMIN_IS_CN:
        _skip_mobile_strategies(client)
    return client


def get_client(user_id: str = config.ANON_USER, allow_legacy: bool = False) -> Garmin:
    """从当前用户的 token 缓存恢复会话；没有 token 抛 NotBoundError。"""
    token_dir = resolve_token_dir(user_id, allow_legacy)
    client = _build_client()
    client.login(str(token_dir))
    return client


def login_with_credentials(email: str, password: str, user_id: str) -> Garmin:
    """绑定流程：用账号密码完整登录，token 写入该用户的专属目录。"""
    token_dir = user_token_dir(user_id)
    token_dir.mkdir(parents=True, exist_ok=True)
    client = _build_client(email, password)
    client.login(str(token_dir))
    return client


def drop_tokens(user_id: str) -> None:
    """解绑：删除该用户的 token 目录。"""
    import shutil
    shutil.rmtree(user_token_dir(user_id), ignore_errors=True)


def _skip_mobile_strategies(client: Garmin) -> None:
    """把 _establish_session 换成"只走 DI 交换、失败立即抛出"的版本。

    默认实现的 JWT_WEB 兜底对国内账号必死（mobile.integration 无国内镜像），
    而 DI 交换失败时它仍会去连那个域名白等一个超时。
    """
    def _establish_session(self, ticket, sess=None, service_url=None):
        try:
            self._exchange_service_ticket(ticket, service_url=service_url)
        except Exception as e:
            raise gc_client.GarminConnectAuthenticationError(
                f"DI token exchange failed: {e}"
            ) from e

    client.client._establish_session = types.MethodType(
        _establish_session, client.client
    )
