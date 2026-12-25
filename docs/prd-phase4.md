# 四期 PRD：训练计划（课表）

状态: PM 草案，待用户确认（确认后进 team-architect 出方案）。
候选来源: docs/plan-new-features.md（F2 单独成四期；含「付费/配额」预留评估，见文末）。

背景: coach 目前只生成当日文本建议（advice 表，日粒度）。升级为结构化周计划：
LLM 输出下周逐日课表（类型/距离/配速区间），落库可勾选完成，前后端日历展示。

## US1 结构化周计划生成与存储

- LLM 提示词升级：在现有建议基础上要求输出 JSON 课表，逐日条目
  `{date, type(easy|tempo|interval|long|rest|cross), distance_km, pace, note}`，
  覆盖未来 7 天；解析与校验为 coach.py 纯函数
- 新表 training_plans（user_id, week_start, plan_json, created_at, updated_at），
  每用户每周一份，重新生成覆盖旧的；纯文本建议的存量行为不变
- pytest：合法 JSON 解析入库、缺字段容错（缺 distance 允许）、日期越界拒绝、
  LLM 未配置或输出非 JSON 时降级为现有文本建议不报错

## US2 计划接口

- `POST /api/coach/plan`：生成/重生成本周计划（沿用 advice 限流，按 user 限额）
- `GET /api/coach/plan?week=YYYY-MM-DD`：取某周计划；无计划返回空结构 200
- `PATCH /api/coach/plan/item`：`{date, status: done|skipped}` 勾选完成，
  日期不在计划内返回 404
- 全部按 user_id 过滤（复用 auth.current_user）
- pytest：CRUD 正常流、跨用户隔离、404/限额边界

## US3 前端 calendar 集成

- App.jsx calendar 页：本周课表按日展示（类型/距离/配速），done 划线态，
  勾选框调 PATCH；「生成本周计划」按钮（无计划或想重排时）
- 无 LLM 配置时按钮置灰并提示，回退到现有 advice 展示
- frontend build 绿

## US4 小程序 calendar 集成

- calendar 页同款课表 + 勾选 + 生成按钮，复用同一组接口
- miniprogram logic 单测同步补

## US5 完成度纳入周摘要

- `GET /api/analysis/weekly-report` 增加计划完成字段：
  计划距离 vs 实际距离、完成率（已完成条目数/非 rest 条目数）
- pytest：有计划/无计划、全部跳过、跨周边界三种场景

## 付费/配额预留评估

- user_id 已全链路就绪（绑定/数据/建议均按用户隔离），接配额无结构障碍
- 建议：四期不做付费，只埋配额钩子 —— POST /api/coach/plan 按 user 限流
  （config 可调，默认宽松），商业化阶段再换真实配额/计费

## 边界（不做）

- 不做多周期化课表（v1 只看未来 7 天，不排 4 周计划）
- 不做按完成度自动调整课表（v1 人工勾选 + 手动重生成）
- 不动 Garmin 同步/绑定主流程；不改 advice 文本建议入口
- 课表不推企业微信（推送仍仅恢复摘要/告警）

## Gate

1. 用户确认本 PRD → team-architect 出技术方案（docs/architecture-phase4.md）
2. 方案 gate 后 Dev 拆任务（TDD，pytest 全绿 + frontend build + miniprogram logic 全绿）
