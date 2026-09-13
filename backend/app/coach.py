"""AI 教练：把结构化训练摘要发给 OpenAI 兼容接口，生成中文训练建议。

LLM 只看到 analysis.summarize 的结构化摘要，不喂原始数据：
省 token、保护隐私、输出更聚焦。
"""
import json

import httpx

from . import config

SYSTEM_PROMPT = (
    "你是一位经验丰富的跑步教练，擅长基于训练数据给出可执行的建议。"
    "用户会把近期的训练摘要（JSON）发给你，包含：周跑量、配速趋势、"
    "运动类型分布、平均静息心率、平均睡眠分数，"
    "以及（如有）心率区间时间分布（Z1-Z5 的分钟数与占比）、平均 RPE、主观感受"
    "（后两者为 Garmin 内部刻度原始值，数值越大表示越疲劳/感受越好，不要套用 1-10 标准刻度）。\n"
    "请用中文回答，要求：\n"
    "1. 先用 2-3 句话概括近期训练状态；\n"
    "2. 指出 1-2 个值得注意的问题或积极信号（用数据支撑）；"
    "有心率区间分布时，用它评估强度分布是否合理（如基础期 Z2 占比是否足够）；"
    "有 RPE 时，结合配速/心率判断体感与负荷是否匹配；\n"
    "3. 给出下周的 3 条具体可执行建议；\n"
    "4. 数据不足时明确说明，不要编造；缺少 RPE 或心率区间数据时，"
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
