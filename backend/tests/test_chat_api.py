"""教练追问对话：get_chat_reply 消息组装（截 10 轮）+ chat 路由全套边界。"""
import json
import tempfile
from contextlib import ExitStack
from datetime import date
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app import coach, config, main, storage
from app.storage import connect

_tmpdir = tempfile.mkdtemp()
main.DB = Path(_tmpdir) / "test.db"
storage.init_db(main.DB)

client = TestClient(main.app)


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.setattr("app.config.AUTH_ENABLED", False)
    monkeypatch.setattr("app.config.CHAT_DAILY_LIMIT", 50)
    monkeypatch.setattr("app.config.LLM_API_KEY", "test-key")  # is_configured()=True
    main.advice_limiter._hits.clear()
    with connect(main.DB) as conn:
        conn.execute("DELETE FROM coach_chats")
        conn.execute("DELETE FROM advice")
        conn.execute("DELETE FROM meta")
        conn.execute("DELETE FROM activities")
        conn.execute("DELETE FROM daily_summaries")
    yield


def _capture_llm(payload_box):
    """mock httpx.post，把请求 json 抓进 payload_box，返回固定回复。"""

    class _Resp:
        def raise_for_status(self):
            pass

        def json(self):
            return {"choices": [{"message": {"content": "收到，建议减量。"}}]}

    def _fake_post(url, headers=None, json=None, timeout=None):
        payload_box.append(json)
        return _Resp()

    return _fake_post


# ---- coach.get_chat_reply 纯函数侧（mock httpx） ----


def test_get_chat_reply_sends_summary_and_question(monkeypatch):
    box = []
    monkeypatch.setattr(coach.httpx, "post", _capture_llm(box))
    reply = coach.get_chat_reply({"total_distance_km": 42}, [], "为什么这周要减量？")
    assert reply == "收到，建议减量。"
    payload = box[0]
    roles = [m["role"] for m in payload["messages"]]
    assert roles == ["system", "user", "user"]
    assert "为什么这周要减量？" in payload["messages"][-1]["content"]


def test_get_chat_reply_truncates_history_to_last_10_rounds(monkeypatch):
    box = []
    monkeypatch.setattr(coach.httpx, "post", _capture_llm(box))
    history = [
        {"role": "user" if i % 2 == 0 else "assistant", "content": f"m{i}"}
        for i in range(26)  # 13 轮，超过 10 轮窗口
    ]
    coach.get_chat_reply({}, history, "最新问题")
    msgs = box[0]["messages"]
    # system + summary + 20 条历史 + 新问题
    assert len(msgs) == 23
    assert msgs[2]["content"] == "m6"  # 前 6 条被截掉
    assert msgs[-2]["content"] == "m25"
    assert msgs[-1]["content"] == "最新问题"


def test_get_chat_reply_requires_llm(monkeypatch):
    monkeypatch.setattr("app.config.LLM_API_KEY", "")
    with pytest.raises(RuntimeError):
        coach.get_chat_reply({}, [], "hi")


# ---- 路由 ----


def test_chat_first_turn_without_advice_computes_summary():
    with patch("app.main.analysis.summarize", return_value={"km": 10}) as ms, \
         patch("app.main.coach.get_chat_reply", return_value="r") as mg:
        r = client.post("/api/coach/chat", json={"message": "今天练什么？"})
    assert r.status_code == 200
    assert r.json()["reply"] == "r"
    ms.assert_called_once()  # 无 advice 存档 → 现算 summary
    assert mg.call_args[0][0] == {"km": 10}


def test_chat_uses_saved_advice_summary_without_recompute():
    today = date.today().isoformat()
    storage.save_advice(main.DB, today, {"saved": True}, "旧建议", user_id=config.ANON_USER)
    with patch("app.main.analysis.summarize") as ms, \
         patch("app.main.coach.get_chat_reply", return_value="r") as mg:
        r = client.post("/api/coach/chat", json={"message": "追问"})
    assert r.status_code == 200
    ms.assert_not_called()  # 有存档直接复用
    assert mg.call_args[0][0] == {"saved": True}


def test_chat_persists_both_sides_and_history():
    with patch("app.main.coach.get_chat_reply", return_value="回答A"):
        r = client.post("/api/coach/chat", json={"message": "问题A"})
    assert r.status_code == 200
    hist = client.get("/api/coach/chat").json()["items"]
    assert [(h["role"], h["content"]) for h in hist] == [("user", "问题A"), ("assistant", "回答A")]
    # 第二轮：携带历史
    with patch("app.main.coach.get_chat_reply", return_value="回答B") as mg:
        r = client.post("/api/coach/chat", json={"message": "问题B"})
    assert r.status_code == 200
    sent_history = mg.call_args[0][1]
    assert [m["content"] for m in sent_history] == ["问题A", "回答A"]


@pytest.mark.parametrize("msg", ["", "   "])
def test_chat_empty_message_400(msg):
    r = client.post("/api/coach/chat", json={"message": msg})
    assert r.status_code == 400


def test_chat_oversize_message_400():
    r = client.post("/api/coach/chat", json={"message": "x" * 2001})
    assert r.status_code == 400
    with patch("app.main.coach.get_chat_reply", return_value="ok"):
        r = client.post("/api/coach/chat", json={"message": "x" * 2000})
    assert r.status_code == 200  # 边界 2000 字符放行


def test_chat_llm_not_configured_400(monkeypatch):
    monkeypatch.setattr("app.main.coach.is_configured", lambda: False)
    r = client.post("/api/coach/chat", json={"message": "hi"})
    assert r.status_code == 400


def test_chat_llm_failure_502():
    with patch("app.main.coach.get_chat_reply", side_effect=Exception("boom")):
        r = client.post("/api/coach/chat", json={"message": "hi"})
    assert r.status_code == 502


def test_chat_daily_quota_429(monkeypatch):
    monkeypatch.setattr("app.config.CHAT_DAILY_LIMIT", 1)
    with patch("app.main.coach.get_chat_reply", return_value="r"):
        assert client.post("/api/coach/chat", json={"message": "1"}).status_code == 200
        r = client.post("/api/coach/chat", json={"message": "2"})
    assert r.status_code == 429


def test_chat_history_isolated_by_user():
    storage.save_chat(main.DB, "other-user", "user", "别人的秘密")
    with patch("app.main.coach.get_chat_reply", return_value="r"):
        client.post("/api/coach/chat", json={"message": "我的问题"})
    items = client.get("/api/coach/chat").json()["items"]
    assert all("别人的" not in i["content"] for i in items)
    assert len(items) == 2


def test_chat_history_limit_and_delete():
    for i in range(5):
        storage.save_chat(main.DB, config.ANON_USER, "user", f"m{i}")
    items = client.get("/api/coach/chat", params={"limit": 3}).json()["items"]
    assert [i["content"] for i in items] == ["m2", "m3", "m4"]  # 最近 3 条升序
    r = client.delete("/api/coach/chat")
    assert r.status_code == 204
    assert client.get("/api/coach/chat").json()["items"] == []


# ---- 评审修复回归 ----


def test_chat_reply_includes_persisted_id():
    with patch("app.main.coach.get_chat_reply", return_value="r"):
        r = client.post("/api/coach/chat", json={"message": "q"})
    assert r.status_code == 200
    body = r.json()
    assert body["reply"] == "r"
    hist = client.get("/api/coach/chat").json()["items"]
    assert body["id"] == hist[-1]["id"]
    assert hist[-1]["role"] == "assistant"


def test_chat_quota_not_burned_on_llm_failure(monkeypatch):
    monkeypatch.setattr("app.config.CHAT_DAILY_LIMIT", 1)
    with patch("app.main.coach.get_chat_reply", side_effect=Exception("boom")):
        r = client.post("/api/coach/chat", json={"message": "1"})
    assert r.status_code == 502
    with patch("app.main.coach.get_chat_reply", return_value="ok"):
        r = client.post("/api/coach/chat", json={"message": "2"})
    assert r.status_code == 200  # 失败不扣额度，重试可用


def test_chat_summary_compute_failure_502():
    with patch("app.main.analysis.summarize", side_effect=Exception("db down")), \
         patch("app.main.coach.get_chat_reply", return_value="r"):
        r = client.post("/api/coach/chat", json={"message": "hi"})
    assert r.status_code == 502


def test_chat_persist_failure_still_returns_reply():
    with patch("app.main.coach.get_chat_reply", return_value="r"), \
         patch("app.main.storage.save_chat", side_effect=Exception("disk full")):
        r = client.post("/api/coach/chat", json={"message": "hi"})
    assert r.status_code == 200  # 回复有效，仅不落历史


def test_get_chat_reply_normalizes_dangling_history(monkeypatch):
    box = []
    monkeypatch.setattr(coach.httpx, "post", _capture_llm(box))
    # 悬空历史：以 assistant 开头、结尾 dangling user（并发交错残留）
    history = [
        {"role": "assistant", "content": "orphan-a"},
        {"role": "user", "content": "u1"},
        {"role": "assistant", "content": "a1"},
        {"role": "user", "content": "dangling"},
    ]
    coach.get_chat_reply({}, history, "new")
    msgs = box[0]["messages"]
    contents = [m["content"] for m in msgs]
    assert "orphan-a" not in contents
    assert "dangling" not in contents  # 悬空 user 被丢弃，避免连续 user role
    assert contents[-1] == "new"


def test_list_daily_range_days_clamped_at_storage(tmp_path):
    from app import storage

    db = tmp_path / "t.db"
    storage.init_db(db)
    for i in range(3):
        storage.upsert_daily(db, f"2026-10-{i + 1:02d}", {"totalSteps": 1}, None)
    rows = storage.list_daily_range(db, days=0)  # 钳到 1，负数 LIMIT 不会拖出全表
    assert len(rows) == 1
    rows = storage.list_daily_range(db, days=-5)
    assert len(rows) == 1
