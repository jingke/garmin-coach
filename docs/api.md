# Garmin Coach API 契约

供 Web 前端（React）与将来的 Android / iOS 客户端共用。
Base URL 开发环境：`http://localhost:8000`，前端已通过 Vite proxy 转发 `/api`。

## 端点一览

### GET /api/health
服务健康检查。

响应：
```json
{ "status": "ok", "last_sync": "2026-09-07T10:00:00", "llm_configured": true }
```

### POST /api/sync
从 Garmin Connect 拉取数据落库。注意限流，客户端应限制调用频率（建议每天 ≤ 3 次）。

Query 参数：`activity_limit`（默认 50，最大 200）、`daily_days`（默认 14，最大 60）

响应：
```json
{ "activities_synced": 50, "daily_synced": 14, "details_synced": 8, "details_failed": 0 }
```

说明：`details_synced` 是本次增量回填的活动明细数（训练效应 / RPE / 心率区间分布，
每个活动首次回填需 2 次额外 API 调用，已回填过的不会重复拉取）。

### GET /api/activities
活动列表（按时间倒序）。

Query 参数：`limit`（默认 50）、`offset`（默认 0）

响应：
```json
{
  "items": [
    {
      "activity_id": 12345678,
      "start_time": "2026-09-01 06:30:00",
      "name": "晨跑",
      "sport": "running",
      "distance_m": 10000.0,
      "duration_s": 3300.0,
      "avg_hr": 152.0,
      "max_hr": 178.0,
      "calories": 620.0,
      "rpe": 10.0,
      "feel": 100,
      "training_load": 155.1,
      "aerobic_te": 3.6,
      "anaerobic_te": 0.0,
      "te_label": "AEROBIC_BASE",
      "avg_cadence": 190.1,
      "elevation_gain": 2.0,
      "hr_zones_json": "[{\"zoneNumber\": 2, \"secsInZone\": 2949.8, \"zoneLowBoundary\": 130}]"
    }
  ]
}
```

其中 `rpe` / `feel` 为 Garmin 内部刻度原始值（未评分或未回填时为 null）；
`hr_zones_json` 为按用户心率区间设置统计的各区间秒数。

### GET /api/activities/{activity_id}
单次活动的完整原始数据（Garmin 原始 JSON，含心率区间、步频等全部字段）。
404：活动不存在。

### GET /api/daily
每日健康摘要（步数、静息心率、压力、睡眠分），按日期倒序。

Query 参数：`days`（默认 14，最大 90）

响应：
```json
{
  "items": [
    { "date": "2026-09-06", "steps": 9876, "resting_hr": 52, "stress_avg": 30, "sleep_score": 85 }
  ]
}
```

### GET /api/analysis/summary
训练分析摘要（本地计算，不调 AI）。

响应：
```json
{
  "activity_count": 42,
  "total_distance_km": 380.5,
  "total_duration_h": 35.2,
  "by_sport": { "running": 30, "cycling": 12 },
  "weekly_volume": [ { "week": "2026-W36", "distance_km": 32.0, "duration_min": 180.5, "count": 4 } ],
  "pace_trend": [ { "week": "2026-W36", "avg_pace": "5'30\"", "runs": 3 } ],
  "avg_resting_hr": 51.5,
  "avg_sleep_score": 84.0,
  "hr_zone_distribution": {
    "total_min": 362.2,
    "minutes": { "Z1": 37.1, "Z2": 298.9, "Z3": 11.5, "Z4": 14.7, "Z5": 0.0 },
    "pct": { "Z1": 10.2, "Z2": 82.5, "Z3": 3.2, "Z4": 4.1, "Z5": 0.0 }
  },
  "avg_rpe": 11.7
}
```

`hr_zone_distribution` / `avg_rpe` 在缺少明细数据时为 null。

### POST /api/coach/advice
生成 AI 训练建议（需要后端配置 LLM_API_KEY）。
**缓存优先**：当天已有建议时直接返回缓存，不调用 LLM。

响应：
```json
{ "date": "2026-09-15", "summary": { "...": "同 analysis/summary" }, "advice": "近两周跑量稳步上升……", "cached": false }
```
`cached: true` 表示返回的是当天已有缓存，未调用 LLM。

### POST /api/coach/advice/regenerate
强制重新生成当天建议（覆盖缓存）。响应格式同上，`cached` 始终为 false。

### GET /api/coach/advice?date=YYYY-MM-DD
取指定日期的 AI 建议。404：该日期暂无建议。

响应：
```json
{ "date": "2026-09-13", "summary": {...}, "advice": "...", "cached": true }
```

### GET /api/coach/advice/calendar?month=YYYY-MM
返回指定月份有 AI 建议的日期列表（用于日历标记）。

响应：
```json
{ "month": "2026-09", "dates": ["2026-09-13", "2026-09-22"] }
```

## 错误格式

```json
{ "detail": "错误描述" }
```
- 400：客户端问题（未配置凭据 / 无数据）
- 404：资源不存在
- 502：上游失败（Garmin 或 LLM）

## 移动端接入建议

- 直接消费以上 REST 接口，无需改动后端。
- iOS：SwiftUI + URLSession；Android：Kotlin + Retrofit。两者都按本文档的 JSON 建模即可。
- 将来若要多用户，需在 API 前加认证层（JWT），当前版本默认单用户本地部署。
