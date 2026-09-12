"""garmin_client 的中国区登录适配回归测试（不发真实网络请求）。"""
import pytest
from garminconnect import client as gc_client

from app import garmin_client


@pytest.fixture(autouse=True)
def restore_di_token_url(monkeypatch):
    monkeypatch.setattr(gc_client, "DI_TOKEN_URL", gc_client.DI_TOKEN_URL)


def test_cn_patch_points_di_exchange_at_cn_mirror():
    garmin_client._patch_cn_endpoints()
    assert gc_client.DI_TOKEN_URL == (
        "https://diauth.garmin.cn/di-oauth2-service/oauth/token"
    )


def _make_cn_client():
    return garmin_client.Garmin(email="a@b.c", password="pw", is_cn=True)


def test_cn_skip_mobile_strategies_no_jwt_web_fallback(monkeypatch):
    """DI 交换失败必须立即报错，不能回落到不可达的 mobile.integration 兜底。"""
    client = _make_cn_client()
    garmin_client._skip_mobile_strategies(client)

    def boom(self, ticket, service_url=None):
        raise gc_client.GarminConnectConnectionError("network dead")

    monkeypatch.setattr(gc_client.Client, "_exchange_service_ticket", boom)
    # JWT_WEB 兜底会走这个 session 的 GET，禁止它发出任何请求
    monkeypatch.setattr(
        client.client.cs,
        "get",
        lambda *a, **k: pytest.fail("JWT_WEB fallback must not be attempted"),
    )

    with pytest.raises(gc_client.GarminConnectAuthenticationError):
        client.client._establish_session("ST-ticket")
    assert client.client.jwt_web is None


def test_cn_skip_mobile_strategies_di_success_sets_token(monkeypatch):
    """DI 交换成功则直接完成会话建立，不碰 JWT_WEB。"""
    client = _make_cn_client()
    garmin_client._skip_mobile_strategies(client)

    monkeypatch.setattr(
        gc_client.Client,
        "_exchange_service_ticket",
        lambda self, ticket, service_url=None: setattr(self, "di_token", "tok"),
    )
    monkeypatch.setattr(
        client.client.cs,
        "get",
        lambda *a, **k: pytest.fail("JWT_WEB fallback must not be attempted"),
    )

    client.client._establish_session("ST-ticket")
    assert client.client.di_token == "tok"
    assert client.client.jwt_web is None
