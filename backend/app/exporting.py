"""数据导出序列化：activities / daily 展示口径字段 → CSV 或 JSON。

纯函数层（不碰库），CSV 用 csv 模块处理引号转义；
BOM 由 export_payload 加在 body 前缀，响应层直接透传。
"""
from __future__ import annotations

import csv
import io
import json

ACTIVITY_COLUMNS = [
    "activity_id", "start_time", "name", "sport", "distance_m", "duration_s",
    "avg_hr", "max_hr", "calories", "rpe", "feel", "training_load",
    "aerobic_te", "anaerobic_te", "te_label", "avg_cadence", "elevation_gain",
]

DAILY_COLUMNS = ["date", "steps", "resting_hr", "stress_avg", "sleep_score"]

KIND_COLUMNS = {"activities": ACTIVITY_COLUMNS, "daily": DAILY_COLUMNS}


def _cell(value):
    """None→空串；前导 =+-@ 的字符串加 ' 中和，防表格软件公式注入。"""
    if value is None:
        return ""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@"):
        return "'" + value
    return value


def _to_csv(rows: list[dict], columns: list[str]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(columns)
    for r in rows:
        writer.writerow([_cell(r.get(c)) for c in columns])
    return buf.getvalue()


def activities_csv(rows: list[dict]) -> str:
    return _to_csv(rows, ACTIVITY_COLUMNS)


def daily_csv(rows: list[dict]) -> str:
    return _to_csv(rows, DAILY_COLUMNS)


def export_payload(
    rows: list[dict], kind: str, fmt: str, date_str: str,
) -> tuple[str, str]:
    """返回 (body, media_type)；csv 带 BOM 前缀。kind/fmt 非法抛 ValueError。"""
    columns = KIND_COLUMNS.get(kind)
    if columns is None:
        raise ValueError(f"不支持的导出类型: {kind}")
    if fmt == "csv":
        return "\ufeff" + _to_csv(rows, columns), "text/csv; charset=utf-8"
    if fmt == "json":
        return json.dumps(
            {"items": rows, "exported_at": date_str}, ensure_ascii=False
        ), "application/json"
    raise ValueError(f"不支持的导出格式: {fmt}")
