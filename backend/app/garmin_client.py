"""Garmin Connect 客户端：登录（带 token 缓存）与数据拉取。

garminconnect 0.3.x 自带 token 缓存：login(tokenstore) 能恢复就恢复，
否则完整登录并自动把 token 写回 tokenstore，避免频繁触发风控。
中国区账号需 is_cn=True。
"""
import types

from garminconnect import Garmin
from garminconnect import client as gc_client

from . import config


def _patch_cn_endpoints() -> None:
    """中国区登录修复：garminconnect 0.3.x 的 DI token 交换硬编码了
    diauth.garmin.com，国内网络不可达（SSL 被重置/超时）；中国区有独立镜像
    diauth.garmin.cn（已验证在线）。注意 mobile.integration.garmin.cn 不存在，
    JWT_WEB 兜底不可用，DI 交换必须成功。
    """
    gc_client.DI_TOKEN_URL = "https://diauth.garmin.cn/di-oauth2-service/oauth/token"


def get_client() -> Garmin:
    if not config.GARMIN_EMAIL or not config.GARMIN_PASSWORD:
        raise RuntimeError(
            "未配置 GARMIN_EMAIL / GARMIN_PASSWORD，请先在 backend/.env 中填写"
        )
    if config.GARMIN_IS_CN:
        _patch_cn_endpoints()
    client = Garmin(
        email=config.GARMIN_EMAIL,
        password=config.GARMIN_PASSWORD,
        is_cn=config.GARMIN_IS_CN,
    )
    # 中国区：移动登录策略依赖不存在的 mobile.integration.garmin.cn，
    # 只会白等超时，直接跳过（仅剩的门户策略走 connect.garmin.cn，可正常建立会话）
    if config.GARMIN_IS_CN:
        _skip_mobile_strategies(client)
    # 有缓存 token 则直接恢复会话；否则完整登录并把 token 写回 token_dir
    client.login(str(config.GARMIN_TOKEN_DIR))
    return client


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
