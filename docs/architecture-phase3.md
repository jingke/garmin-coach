# 三期技术方案：恢复度面板 + 周报分享卡片 + 企业微信定时推送

输入: docs/prd-phase3.md（已确认）。产出: 本方案（对应 skill 契约的 architecture 产出）。

## 方案概述（≤5 行）

三期全部复用现有分层：storage 读扩展、analysis 加纯函数、main.py 加 3 个只读接口、
wecom 加 asyncio 定时任务（不引 APScheduler 新依赖）、双前端各加一个区块/页面能力。
无新框架、无新表、无迁移。任务可拆为 6 个 ≤2 天任务。

## 改动清单

| 文件 | 改什么 | 覆盖验收标准 |
| --- | --- | --- |
| backend/app/storage.py | `list_daily` 加 `include_raw: bool = False`，True 时额外 SELECT raw_json | US1.1（睡眠时长来源） |
| backend/app/analysis.py | 新增 `parse_sleep_minutes(raw_json)`；`recovery_series(daily_rows)`（逐日 RHR/睡眠分/时长/压力/steps + recovery_score 纯函数评分）；`weekly_report(activities, daily)` | US1.1、US3.1 |
| backend/app/main.py | 新增 `GET /api/analysis/recovery`、`GET /api/analysis/weekly-report`（均 Depends(auth.current_user)，空数据 200）；lifespan 启动 push 后台任务；sync 失败路径接入告警 | US1.1、US3.1、US4.1、US4.2 |
| backend/app/push.py（新） | asyncio 定时任务：每天 07:30 摘要推送（WECOM_DAILY_PUSH 开关，默认关）；sync 告警 30 分钟内存去重；均调 wecom.send_text，纯函数 `build_daily_text`/`should_alert` 可测 | US4.1、US4.2 |
| backend/app/config.py | 新增 `WECOM_DAILY_PUSH`（默认 false）、`WECOM_OWNER_ID`（企业微信成员 userid，空则不推） | US4.1 |
| backend/tests/test_analysis.py | recovery_series / parse_sleep_minutes / weekly_report 用例：正常、缺字段容错、数据不足 null、本周无数据 | US1.1、US3.1 |
| backend/tests/test_api.py | 两新接口 200/空态/用户隔离；sync 失败告警触发 | US1.1、US3.1、US4.2 |
| backend/tests/test_push.py（新） | mock wecom.send_text：开关关不推、有/无数据文案、告警去重 | US4.1、US4.2 |
| frontend/src/App.jsx | Dashboard 加「恢复度」区块：评分卡 + 14 天 RHR/睡眠/压力 SVG 折线（自绘 polyline）+ 空态；api.js 加 recovery/weeklyReport | US1.2 |
| miniprogram/pages/dashboard/* | 同款恢复度区块（评分卡 + 简版趋势），api 封装复用 | US1.3 |
| miniprogram/pages/calendar/* | 「生成周报」按钮 → canvas 2d 绘制分享卡 → canvasToTempFilePath → 保存相册 + onShareAppMessage | US3.2 |
| miniprogram/tests/** | dashboard 恢复度、weekly-report 数据组装用例 | US1.3 |
| .env.example | 补 WECOM_DAILY_PUSH / WECOM_OWNER_ID 空占位 | US4.1 |

## 接口/数据结构变化

`GET /api/analysis/recovery?days=14`
```json
{
  "days": [
    {"date": "2026-12-23", "resting_hr": 52, "sleep_score": 82,
     "sleep_minutes": 402, "stress_avg": 31, "steps": 9234}
  ],
  "today": {"recovery_score": 78, "factors": {"sleep": 82, "rhr_delta": -1, "stress": 31}}
}
```
- recovery_score 规则（纯函数，三因子加权，各因子先归一到 0-100）：
  sleep_score 权重 0.5；rhr_delta = 今日 RHR - 近 7 日均值，偏移 +5 内线性给分，权重 0.3；
  stress_avg 反向归一，权重 0.2。任一因子缺数据 → 该因子按中性 60 分计并在响应标注
  `"partial": true`；全部缺数据 → today 为 null。
- 睡眠时长解析：raw_json.sleep.dailySleepDTO.sleepTimeSeconds/60，深睡/浅睡/REM 同路径
  解析备用；字段缺失返回 None，不抛异常。

`GET /api/analysis/weekly-report`
```json
{
  "week_start": "2026-12-18", "days": 7,
  "distance_km": 32.4, "duration_h": 3.8, "activity_count": 4,
  "pace_trend": [], "avg_sleep_score": 79, "avg_rpe": 13.2,
  "prev_distance_km": 28.0
}
```
- 口径：rolling 最近 7 天（含今天）+ 前一个 7 天环比，避开跨月/跨年周界问题。
- 结构化数据不写死文案，分享卡文案由小程序前端拼装。

定时推送：
- lifespan（`app = FastAPI(lifespan=...)`）启动 `asyncio.create_task(push.scheduler_loop())`；
  循环内 sleep 到下一个 07:30（Asia/Shanghai）。
- 推送对象：config.WECOM_OWNER_ID（企业微信成员 userid，与 mp openid 不同体系，须单独配置）。
- 组数据：recovery_series 近 2 天 + weekly 摘要；库中无数据 → 推「暂无数据，请先同步」。
- 同步告警：/api/sync 的 502 分支调 push.alert_sync_failure(str(e))，内存记 last_alert_at，
  30 分钟内重复失败不推；428/400（用户侧问题）不告警。

## 风险与决策

- 定时任务用 asyncio 而非 APScheduler：不引新依赖，单进程够用；多副本部署会重复推送，
  当前 compose 单 backend 无此问题，文档注明即可。
- WECOM_OWNER_ID 单独配置：wechat_openid（mp 体系）不能直接作企业微信 userid，
  S0 已验证 send_text 需要成员 userid。
- list_daily 用可选参数而非新函数：避免重复查询逻辑，老调用方行为不变。
- 放弃方案：后端生成分享卡图片（引 canvas 依赖、版式迭代慢）；图表库（PRD 边界，数据点少）。

## 测试策略

- 新增：test_analysis.py 补 recovery/weekly_report 纯函数（容错/空态/环比）；
  test_api.py 补两接口与隔离、sync 告警；test_push.py mock send_text 覆盖开关/文案/去重。
- 修改：storage list_daily include_raw 用例；miniprogram logic 补 dashboard 恢复度组装。
- Gate 验证：pytest 全绿 + frontend build + miniprogram logic 全绿（沿用二期 gate 命令）。

## 任务拆分（Dev，每个 ≤2 天、可独立验证）

1. T1 F1 后端：storage include_raw + analysis recovery 纯函数 + /api/analysis/recovery + 测试
2. T2 F3 后端：analysis weekly_report + /api/analysis/weekly-report + 测试
3. T3 F4 后端：push.py + config + lifespan + sync 告警 + 测试
4. T4 F1 前端：App.jsx 恢复度区块（SVG 折线 + 评分卡 + 空态）+ build
5. T5 F1 小程序：dashboard 恢复度区块 + logic 测试
6. T6 F3 小程序：calendar 周报分享卡（canvas + 保存/转发）
