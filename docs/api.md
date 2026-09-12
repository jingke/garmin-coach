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
{ "activities_synced": 50, "daily_synced": 14 }
```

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
      "calories": 620.0
    }
  ]
}
```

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
  "avg_sleep_score": 84.0
}
```

### POST /api/coach/advice
生成 AI 训练建议（需要后端配置 LLM_API_KEY）。

响应：
```json
{ "summary": { "...": "同 analysis/summary" }, "advice": "近两周跑量稳步上升……" }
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
