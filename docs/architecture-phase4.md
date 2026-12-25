# 四期技术方案：训练计划（课表）

对应 PRD: docs/prd-phase4.md（已确认）。任务粒度每个 ≤2 天。

## 方案概述

复用现有 advice 链路模式：LLM 一次调用要求输出 JSON 课表，纯函数解析校验，
落新表 training_plans（每用户一份滚动 7 天计划），状态勾选存同表 JSON 列。
weekly_report 增加计划完成度聚合。前后端 calendar 复用现有接口封装模式。
不引入新依赖；配额钩子用 meta 表按日计数（持久、可测）。

## 改动清单

| 文件 | 改什么 | 覆盖验收 |
|---|---|---|
| backend/app/coach.py | PLAN_SYSTEM_PROMPT（要求严格 JSON 课表）、`get_plan(summary)`、纯函数 `parse_plan(text, today)`（提取首个 JSON 块/校验日期在 today..today+6/type 枚举/distance 缺省容忍，非法返回 None） | US1 |
| backend/app/storage.py | 新表 training_plans(user_id, week_start, plan_json, statuses_json, created_at, updated_at, PK(user_id, week_start))；`save_plan/get_plan(db, week, user_id)/update_plan_status(db, week, date, status, user_id)` | US1/US2 |
| backend/app/config.py | `PLAN_REGEN_LIMIT_PER_DAY`（默认 10，配额钩子） | 配额预留 |
| backend/app/main.py | POST /api/coach/plan（限流+按用户日配额计数写 meta `plan_regen:{user_id}:{date}`，超限 429；LLM 未配置 400；输出非 JSON 时降级为 save_advice 文本建议返回 plan:null）、GET /api/coach/plan?week=（无计划空结构 200）、PATCH /api/coach/plan/item（date/status，日期不在计划 404）；weekly_report 路由传入计划完成度 | US2/US5 |
| backend/app/analysis.py | `plan_completion(plan_items, statuses, activities)` 纯函数：planned_km/actual_km/completion_rate（done 数/非 rest 条目数）；weekly_report 增加 plan 字段（无计划为 null） | US5 |
| frontend/src/api.js | `genPlan/getPlan/patchPlanItem` 封装 | US3 |
| frontend/src/App.jsx | calendar 页新增本周课表区块：逐日条目（类型/距离/配速）、done 划线、勾选调 PATCH、「生成本周计划」按钮（health.llm_configured=false 置灰）；plan 为空回退现有 advice 展示 | US3 |
| miniprogram/pages/calendar/* + utils/request.js | 同款课表区块 + 勾选 + 生成按钮 | US4 |

## 接口/数据结构变化

- POST /api/coach/plan → `{week_start, plan: [{date,type,distance_km,pace,note,status}] , advice: null, updated_at}`（降级时 plan:null 且 advice 为文本）
- GET /api/coach/plan?week=YYYY-MM-DD → 命中覆盖该区间的计划（week_start<=week<week_start+7），无则 `{plan: null}`
- PATCH /api/coach/plan/item `{date, status}` → 更新 statuses_json；status ∈ done|skipped，计划外日期 404
- 课表条目 type 枚举: easy|tempo|interval|long|rest|cross；distance_km/pace/note 可缺省（rest/cross 无距离）
- weekly_report 响应增加 `plan: {planned_km, actual_km, completion_rate, items}` 或 null
- week 语义：滚动 7 天（生成日起），week_start=生成日（ISO 日期），不做自然周对齐

## 风险与决策

- LLM JSON 输出不稳定 → 解析容错+非 JSON 降级文本建议（放弃严格 response_format：兼容 OpenAI 兼容接口不保证支持）
- 条目状态存 statuses_json 列而非子表（课表整周重写、状态轻量；放弃 items 子表以降低迁移与联表复杂度）
- 配额钩子用 meta 表按日计数（放弃内存计数：重启丢失且不可测），商业化时替换为真实配额
- 每周一份而非多日多份：GET 按覆盖区间匹配，重新生成覆盖（created_at 语义同 advice）

## 任务拆分（Dev gate：每个可独立验证）

- T1 coach.py 提示词+parse/validate 纯函数 + storage training_plans CRUD + pytest
- T2 main.py 三个路由 + 配额钩子 + pytest（含降级、404、429、跨用户隔离）
- T3 analysis.plan_completion + weekly_report 集成 + pytest（三场景）
- T4 前端 calendar 课表区块 + api.js + build
- T5 小程序 calendar 区块 + logic 单测

## 测试策略

- 新增：coach 解析（合法/缺字段/日期越界/非 JSON）、storage CRUD 与隔离、
  路由（正常流/404/429/配额/降级/跨用户）、plan_completion（有计划/无计划/全跳过/跨周）
- 回归：现有 96 pytest 全绿；frontend build；miniprogram logic 全绿
