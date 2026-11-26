"""二期多用户：绑定/解绑、sync 428、数据隔离、旧库迁移回填。"""
import tempfile
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from garminconnect import GarminConnectAuthenticationError

from app import auth, config, garmin_client, main, storage
from app.storage import connect

# 隔离测试 DB（与 test_auth 同模式）
_tmpdir = tempfile.mkdtemp()
main.DB = Path(_tmpdir) / "test.db"
auth.DB = main.DB
storage.init_db(main.DB)

client = TestClient(main.app)


@pytest.fixture(autouse=True)
def _setup(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "AUTH_ENABLED", True)
    monkeypatch.setattr(config, "AUTH_SECRET", "test-secret")
    monkeypatch.setattr(config, "WECHAT_APPID", "test-appid")
    monkeypatch.setattr(config, "WECHAT_SECRET", "test-secret-wx")
    # token 目录隔离到临时目录，避免碰真实 ~/.garmin-coach
    monkeypatch.setattr(config, "GARMIN_TOKENS_ROOT", tmp_path / "tokens")
    monkeypatch.setattr(config, "GARMIN_TOKEN_DIR", tmp_path / "legacy-tokens")
    main.login_limiter._hits.clear()
    main.advice_limiter._hits.clear()
    with connect(main.DB) as conn:
        conn.execute("DELETE FROM meta WHERE key = 'wechat_openid'")
        conn.execute("DELETE FROM user_bindings")
        conn.execute("DELETE FROM activities")
    yield


class _WxResp:
    def __init__(self, data):
        self._data = data

    def json(self):
        return self._data


def _login(openid):
    with patch("app.auth.httpx.get", return_value=_WxResp({"openid": openid, "session_key": "k"})):
        r = client.post("/api/wechat/login", json={"code": "any"})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_bind_success_and_status():
    h = _login("u-bind")
    with patch("app.garmin_client.login_with_credentials") as m:
        r = client.post("/api/garmin/bind", json={"email": "a@b.com", "password": "pw"}, headers=h)
    assert r.status_code == 200 and r.json()["bound"] is True
    m.assert_called_once_with("a@b.com", "pw", "u-bind")
    r = client.get("/api/garmin/bind", headers=h)
    assert r.json() == {"bound": True, "email": "a@b.com"}


def test_bind_twice_conflict():
    h = _login("u-dup")
    storage.set_binding(main.DB, "u-dup", "a@b.com")
    r = client.post("/api/garmin/bind", json={"email": "x@y.com", "password": "pw"}, headers=h)
    assert r.status_code == 409


def test_bind_bad_credentials_401():
    h = _login("u-bad")
    with patch(
        "app.garmin_client.login_with_credentials",
        side_effect=GarminConnectAuthenticationError("bad creds"),
    ):
        r = client.post("/api/garmin/bind", json={"email": "a@b.com", "password": "wrong"}, headers=h)
    assert r.status_code == 401
    assert client.get("/api/garmin/bind", headers=h).json()["bound"] is False


def test_bind_network_error_502():
    h = _login("u-net")
    with patch(
        "app.garmin_client.login_with_credentials",
        side_effect=OSError("connection reset"),
    ):
        r = client.post("/api/garmin/bind", json={"email": "a@b.com", "password": "pw"}, headers=h)
    assert r.status_code == 502


def test_unbind():
    h = _login("u-unbind")
    storage.set_binding(main.DB, "u-unbind", "a@b.com")
    with patch("app.garmin_client.drop_tokens") as m:
        r = client.delete("/api/garmin/bind", headers=h)
    assert r.status_code == 204
    m.assert_called_once_with("u-unbind")
    assert client.get("/api/garmin/bind", headers=h).json()["bound"] is False


def test_sync_unbound_returns_428():
    h = _login("u-nosync")
    # 确保该用户与 legacy 目录都没有 token
    r = client.post("/api/sync", headers=h)
    assert r.status_code == 428


def test_sync_unbound_cannot_use_legacy_tokens(tmp_path):
    """隔离审查项：legacy 单用户 token 存在时，非 owner 未绑定用户仍 428，
    防止把管理员的 Garmin 会话同步进别人的数据。"""
    legacy = tmp_path / "legacy-tokens"
    legacy.mkdir()
    (legacy / "oauth2_token.json").write_text("{}")
    _login("u-admin")  # 首个登录成为 owner，legacy 兜底只对它生效
    h = _login("u-stranger")
    assert client.post("/api/sync", headers=h).status_code == 428


def test_data_isolation_between_users():
    ha, hb = _login("u-A"), _login("u-B")
    storage.upsert_activity(main.DB, {
        "activityId": 900001, "activityName": "A 的跑步",
        "activityType": {"typeKey": "running"},
        "startTimeLocal": "2026-11-20 07:00:00",
    }, "u-A")
    # A 能看到自己的活动；B 列表为空、详情 404
    ids_a = [x["activity_id"] for x in client.get("/api/activities", headers=ha).json()["items"]]
    assert 900001 in ids_a
    assert client.get("/api/activities", headers=hb).json()["items"] == []
    assert client.get("/api/activities/900001", headers=hb).status_code == 404


def test_old_db_migration_backfills_user():
    """旧结构库（无 user_id、date 单主键）经 init_db 迁移后存量归 owner。"""
    old_db = Path(tempfile.mkdtemp()) / "old.db"
    with connect(old_db) as conn:
        conn.executescript("""
            CREATE TABLE activities (activity_id INTEGER PRIMARY KEY, start_time TEXT,
                name TEXT, sport TEXT, distance_m REAL, duration_s REAL,
                avg_hr REAL, max_hr REAL, calories REAL, raw_json TEXT NOT NULL);
            CREATE TABLE daily_summaries (date TEXT PRIMARY KEY, steps INTEGER,
                resting_hr INTEGER, stress_avg INTEGER, sleep_score INTEGER, raw_json TEXT NOT NULL);
            CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);
            CREATE TABLE advice (date TEXT PRIMARY KEY, summary_json TEXT NOT NULL,
                content TEXT NOT NULL, created_at TEXT NOT NULL);
            INSERT INTO meta VALUES ('wechat_openid', 'owner-openid');
            INSERT INTO activities VALUES (42, '2026-11-01 08:00:00', '旧跑步', 'running',
                5000, 1800, 140, 160, 300, '{}');
            INSERT INTO daily_summaries VALUES ('2026-11-01', 8000, 52, 30, 80, '{}');
            INSERT INTO advice VALUES ('2026-11-01', '{}', '旧建议', '2026-11-01T09:00:00');
        """)
    storage.init_db(old_db)
    assert storage.get_activity(old_db, 42, "owner-openid")["summary"]["name"] == "旧跑步"
    assert storage.get_activity(old_db, 42, "other") is None
    assert storage.list_daily(old_db, 7, "owner-openid")[0]["date"] == "2026-11-01"
    assert storage.get_advice(old_db, "2026-11-01", "owner-openid")["content"] == "旧建议"
