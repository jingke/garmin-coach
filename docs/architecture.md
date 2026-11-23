# 商用化 v2（一期）技术方案

## 方案概述
纯增量改动：后端加 1 个接口 + 2 处加固，小程序加 1 个页面 + 2 处增强。
复用现有 analysis/storage 纯函数模式；不引入新依赖；Web 前端不动
（它未使用 /api/activities/{id}，改响应形状无兼容风险）。
发现：US3（建议日历页）此前已实现，本期零改动。

## 改动清单

| 文件 | 改什么 | 覆盖验收 |
|---|---|---|
| backend/app/analysis.py | 新增 `weekly_zone_distribution(acts, weeks=4)`：按 ISO 周聚合跑步 hr_zones_json 分钟数/占比 | US1 区间分布 |
| backend/app/main.py | 新增 `GET /api/analysis/weekly-trend?weeks=12`（weekly_volume 尾部 N 周 + 最近 4 周 zone 分布）；sync 调 service 重试版 | US1 |
| backend/app/service.py | `is_network_error()` + `_with_retry()`（最多 2 次退避，仅网络类异常）；sync_all 三个子步骤套用 | US4 重试 |
| backend/app/ratelimit.py | 新增内存滑动窗口限流依赖 `RateLimiter(per_minute=20)`，超限 429 | US4 限流 |
| backend/app/main.py | /api/wechat/login 与 POST /api/coach/advice 挂限流依赖 | US4 限流 |
| backend/app/storage.py + main.py | get_activity 返回改为 `{summary: 行字段, hr_zones: 解析后数组, detail: 原 detail_json/raw_json}` | US2 详情 |
| miniprogram/utils/request.js | 401 时 await app.login() 后重放原请求一次，仍 401 才 reject | US4 自动重登 |
| miniprogram/pages/dashboard/* | 新增周跑量柱状图（WXML view 条）+ 最近 4 周心率区间堆叠条；活动项可点击跳详情 | US1/US2 |
| miniprogram/pages/activity-detail/* | 新页面：详情字段 + 心率区间条 + TE + 「AI 点评」按钮（POST advice 展示，空态文案） | US2 |
| miniprogram/app.json | 注册 activity-detail 页 | US2 |

## 接口/数据结构变化

`GET /api/analysis/weekly-trend?weeks=12` →
```json
{"weeks": [{"week": "2026-W44", "distance_km": 27.3, "duration_min": 180.0, "count": 4}],
 "zones": [{"week": "2026-W44", "minutes": {"Z1": 60.0}, "pct": {"Z1": 50.0}}]}
```
- `weeks` 为升序尾部 N 周（默认 12，上限 26）；`zones` 固定最近 4 周、仅跑步、无数据时为空数组

`GET /api/activities/{id}` 响应形状改为 `{summary, hr_zones, detail}`（Web 前端无调用方）
- `summary`：列表同名字段（含 te_label、hr_zones_json 原样保留）
- `hr_zones`：`[{"zoneNumber":1,"secsInZone":1234,...}]` 或 null

429：`{"detail": "请求过于频繁，请稍后再试"}`，带 `Retry-After`

## 风险与决策
- 限流是单进程内存实现：uvicorn 单进程够用，多副本需换 Redis——二期再说。
- 重试仅对网络类异常（SSLError/Timeout/ConnectionError/requests/curl_cffi RequestException），
  业务异常（登录失败 400）不重试。放弃方案：整函数级盲重试（会放大限流风险）。
- 图表用 WXML view 画条，不引 echarts：省包体积、避免兼容坑；柱状图仅展示量级。
- hr_zones_json 只有跑步类且有明细的活动才有，前端必须容忍 zones 为空。

## 测试策略
- 新增 test_analysis.py 用例：weekly_zone_distribution 分周聚合、占比、空数据
- 新增 test_service.py 用例：网络异常重试 2 次后成功、业务异常不重试
- 新增 test_ratelimit.py：21 次连打登录/建议 → 第 21 次 429
- 新增 test_main_api 用例：weekly-trend 尾部裁剪、activity 详情新形状
- 小程序侧：pytest 不适用，用 devtools automator 截图人工验证（dashboard 图表、详情页、401 重放）

## 任务清单（每任务可独立验证，建议各 1 commit）
- T1 analysis.weekly_zone_distribution + 单测
- T2 main.py weekly-trend 接口 + 接口测试
- T3 service 重试 + 单测
- T4 ratelimit + 挂载 + 单测
- T5 storage.get_activity 新形状 + 单测
- T6 request.js 401 重放（devtools automator 验证）
- T7 dashboard 图表 + 活动可点击（截图验证）
- T8 activity-detail 页 + app.json 注册（截图验证）
