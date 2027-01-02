"""AI 教练：把结构化训练摘要发给 OpenAI 兼容接口，生成中文训练建议。

LLM 只看到 analysis.summarize 的结构化摘要，不喂原始数据：
省 token、保护隐私、输出更聚焦。
"""
import json
import re
from datetime import date, timedelta

import httpx

from . import config

SYSTEM_PROMPT = (
    "你是一位经验丰富的跑步教练，擅长基于训练数据给出可执行的建议。"
    "用户会把近期的训练摘要（JSON）发给你，包含：周跑量、配速趋势、"
    "运动类型分布、平均静息心率、平均睡眠分数，"
    "以及（如有）心率区间时间分布（Z1-Z5 的分钟数与占比）、平均 RPE、主观感受"
    "（后两者为 Garmin 内部刻度原始值，数值越大表示越疲劳/感受越好，不要套用 1-10 标准刻度）。\n"
    "请用中文回答，务必言简意赅、直击要害：\n"
    "1. 用 1-2 句话概括近期训练状态（带关键数字）；\n"
    "2. 只指出最值得关注的 1-2 个问题或积极信号（用数据支撑，不面面俱到）；"
    "有心率区间分布时，用它评估强度分布是否合理（如基础期 Z2 占比是否足够）；"
    "有 RPE 时，结合配速/心率判断体感与负荷是否匹配；\n"
    "3. 给下周 3 条具体可执行建议，每条一句话、带数字（如距离/配速/心率上限），"
    "针对上面指出的问题，不要泛泛的「注意休息」式套话；\n"
    "4. 全文不超过 250 字；数据不足时明确说明，不要编造；缺少 RPE 或心率区间数据时，"
    "可以提醒用户在 Garmin 端记录运动后感受和 RPE，能显著提高强度判断精度。"
)


def is_configured() -> bool:
    return bool(config.LLM_API_KEY)


def build_user_message(summary: dict) -> str:
    return "这是我最近的运动数据摘要，请分析并给出建议：\n" + json.dumps(
        summary, ensure_ascii=False, indent=2
    )


def get_advice(summary: dict) -> str:
    if not is_configured():
        raise RuntimeError("未配置 LLM_API_KEY，请在 backend/.env 中填写")
    payload = {
        "model": config.LLM_MODEL,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": build_user_message(summary)},
        ],
    }
    if config.LLM_TEMPERATURE:
        payload["temperature"] = float(config.LLM_TEMPERATURE)
    resp = httpx.post(
        f"{config.LLM_BASE_URL.rstrip('/')}/chat/completions",
        headers={"Authorization": f"Bearer {config.LLM_API_KEY}"},
        json=payload,
        timeout=60,
    )
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"]


# --- 四期：结构化周计划（课表） ---

PLAN_TYPES = ("easy", "tempo", "interval", "long", "rest", "cross")

PLAN_SYSTEM_PROMPT = (
    "你是一位经验丰富的跑步教练。用户会给你近期训练摘要（JSON），"
    "请据此制定从今天起未来 7 天的训练课表。\n"
    "只输出一个 JSON 数组，不要输出任何其他文字。每个元素是一天的安排，字段：\n"
    '"date"：YYYY-MM-DD，必须落在今天起未来 7 天内；\n'
    '"type"：以下之一 easy（轻松跑）|tempo（节奏跑）|interval（间歇）'
    "|long（长距离）|rest（休息）|cross（交叉训练）；\n"
    '"distance_km"：数字，公里数，rest/cross 可省略；\n'
    '"pace"：配速区间字符串（如 "6:00-6:30/km"），可省略；\n'
    '"note"：一句话要点，可省略。\n'
    "强度分布要合理（easy 占比为主，每周至多 1 次间歇/节奏），"
    "数据不足时保守安排，不要编造用户没做过的强度。"
)


def get_plan(summary: dict) -> str:
    """调用 LLM 生成课表原始文本（解析由 parse_plan 负责，便于容错与测试）。"""
    if not is_configured():
        raise RuntimeError("未配置 LLM_API_KEY，请在 backend/.env 中填写")
    payload = {
        "model": config.LLM_MODEL,
        "messages": [
            {"role": "system", "content": PLAN_SYSTEM_PROMPT},
            {"role": "user", "content": build_user_message(summary)},
        ],
    }
    if config.LLM_TEMPERATURE:
        payload["temperature"] = float(config.LLM_TEMPERATURE)
    resp = httpx.post(
        f"{config.LLM_BASE_URL.rstrip('/')}/chat/completions",
        headers={"Authorization": f"Bearer {config.LLM_API_KEY}"},
        json=payload,
        timeout=60,
    )
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"]


# --- 五期：教练追问对话 ---

CHAT_SYSTEM_PROMPT = (
    "你是一位经验丰富的跑步教练，正在与用户进行多轮问答。"
    "第一条用户消息是用户的近期训练摘要（JSON），之后是你们的对话历史，"
    "最后一条是用户的新问题。\n"
    "要求：\n"
    "1. 回答聚焦用户的新问题，结合训练摘要中的数据给出依据；\n"
    "2. 回答简短可执行（3-6 句话），不要重复摘要全文；\n"
    "3. 数据不足时明确说明，不要编造；\n"
    "4. 始终用中文。"
)

CHAT_MAX_HISTORY_ROUNDS = 10  # LLM 上下文只带最近 10 轮对话


def get_chat_reply(summary: dict, history: list[dict], message: str) -> str:
    """多轮追问：summary 快照 + 最近 10 轮历史 + 新问题，单次非流式调用。"""
    if not is_configured():
        raise RuntimeError("未配置 LLM_API_KEY，请在 backend/.env 中填写")
    msgs = [
        {"role": "system", "content": CHAT_SYSTEM_PROMPT},
        {"role": "user", "content": build_user_message(summary)},
    ]
    window = history[-2 * CHAT_MAX_HISTORY_ROUNDS:]
    # 角色归一化：从 user 起、到 assistant 止，丢弃悬空/交错残留，避免连续同 role
    if window and window[0]["role"] != "user":
        window = window[1:]
    if window and window[-1]["role"] != "assistant":
        window = window[:-1]
    msgs += [{"role": m["role"], "content": m["content"]} for m in window]
    msgs.append({"role": "user", "content": message})
    payload = {
        "model": config.LLM_MODEL,
        "messages": msgs,
    }
    if config.LLM_TEMPERATURE:
        payload["temperature"] = float(config.LLM_TEMPERATURE)
    resp = httpx.post(
        f"{config.LLM_BASE_URL.rstrip('/')}/chat/completions",
        headers={"Authorization": f"Bearer {config.LLM_API_KEY}"},
        json=payload,
        timeout=60,
    )
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"]


def parse_plan(text: str, today: str | date | None = None) -> list[dict] | None:
    """从 LLM 输出提取并校验课表 JSON 数组；任何不合法都返回 None（调用方降级处理）。

    - 提取首个 [...] 块容错 markdown 包裹；非 JSON / 非数组返回 None
    - 每条必须：date 合法且在 [today, today+6] 内、type 属于 PLAN_TYPES
    - distance_km 缺省为 None；数值非法则整条解析失败
    """
    if today is None:
        today = date.today()
    if isinstance(today, str):
        today = date.fromisoformat(today)

    m = re.search(r"\[.*\]", text, re.S)
    if not m:
        return None
    try:
        items = json.loads(m.group(0))
    except json.JSONDecodeError:
        return None
    if not isinstance(items, list) or not items:
        return None

    out = []
    for it in items:
        if not isinstance(it, dict):
            return None
        try:
            d = date.fromisoformat(str(it.get("date", "")))
        except ValueError:
            return None
        if not (today <= d <= today + timedelta(days=6)):
            return None
        t = str(it.get("type", "")).strip().lower()
        if t not in PLAN_TYPES:
            return None
        dist = it.get("distance_km")
        if dist is not None:
            try:
                dist = float(dist)
            except (TypeError, ValueError):
                return None
        out.append({
            "date": d.isoformat(),
            "type": t,
            "distance_km": dist,
            "pace": it.get("pace"),
            "note": it.get("note"),
        })
    return out
