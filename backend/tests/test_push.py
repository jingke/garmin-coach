"""push 层测试：每日推送文案、开关、同步告警去重。"""
import time

import pytest

from app import push


def test_build_daily_text_with_data():
    text = push.build_daily_text({
        "today": {"recovery_score": 78, "factors": {"sleep": 82, "rhr_delta": -1, "stress": 31},
                  "partial": False},
        "days": [{"date": "2026-12-23", "sleep_minutes": 402}],
    })
    assert "78" in text
    assert "402" in text


def test_build_daily_text_no_data():
    assert "请先同步" in push.build_daily_text(None)
    assert "请先同步" in push.build_daily_text({"today": None, "days": []})


def test_daily_push_disabled_no_send(monkeypatch):
    monkeypatch.setattr("app.config.WECOM_DAILY_PUSH", False)
    monkeypatch.setattr("app.config.WECOM_OWNER_ID", "owner")
    called = []
    monkeypatch.setattr("app.wecom.send_text", lambda uid, msg: called.append(uid))
    push.push_daily_summary(db_path=None)
    assert called == []


def test_daily_push_no_owner_no_send(monkeypatch):
    monkeypatch.setattr("app.config.WECOM_DAILY_PUSH", True)
    monkeypatch.setattr("app.config.WECOM_OWNER_ID", "")
    called = []
    monkeypatch.setattr("app.wecom.send_text", lambda uid, msg: called.append(uid))
    push.push_daily_summary(db_path=None)
    assert called == []


def test_daily_push_sends_to_owner(monkeypatch):
    monkeypatch.setattr("app.config.WECOM_DAILY_PUSH", True)
    monkeypatch.setattr("app.config.WECOM_OWNER_ID", "owner")
    monkeypatch.setattr("app.push._load_recovery", lambda db: {
        "today": {"recovery_score": 80}, "days": [{"date": "2026-12-23", "sleep_minutes": 400}],
    })
    sent = []
    monkeypatch.setattr("app.wecom.send_text", lambda uid, msg: sent.append((uid, msg)))
    push.push_daily_summary(db_path=None)
    assert len(sent) == 1 and sent[0][0] == "owner"


def test_should_alert_dedup_window():
    now = time.time()
    assert push.should_alert(None, now) is True
    assert push.should_alert(now - 10, now) is False        # 10 分钟前告警过
    assert push.should_alert(now - 31 * 60, now) is True    # 31 分钟前，超出窗口


def test_alert_sync_failure_sends_and_dedups(monkeypatch):
    monkeypatch.setattr("app.config.WECOM_OWNER_ID", "owner")
    sent = []
    monkeypatch.setattr("app.wecom.send_text", lambda uid, msg: sent.append(msg))
    push.reset_alert_state()
    assert push.alert_sync_failure("boom") is True
    assert len(sent) == 1 and "boom" in sent[0]
    # 30 分钟内重复失败不推
    assert push.alert_sync_failure("boom again") is False
    assert len(sent) == 1
    # 模拟窗口过期
    push._last_alert_at = time.time() - 31 * 60
    assert push.alert_sync_failure("after window") is True
    assert len(sent) == 2


def test_alert_swallows_send_error(monkeypatch):
    """wecom 网络异常不能让同步接口的 502 响应变成 500。"""
    monkeypatch.setattr("app.config.WECOM_OWNER_ID", "owner")
    def boom(uid, msg):
        raise RuntimeError("wecom down")
    monkeypatch.setattr("app.wecom.send_text", boom)
    push.reset_alert_state()
    assert push.alert_sync_failure("x") is False  # 不向上抛
