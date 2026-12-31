# 五期 PRD：数据导出 + 教练追问对话

状态: PM 草案，待用户确认（确认后进 team-architect 出方案）。
候选来源: docs/plan-new-features.md（F7 + F8；F5/F6 继续搁置，视反馈再排）。

## 背景

- **F7 数据导出**：用户数据（活动/日汇总）只存在于本系统内，无法拿回本地做二次分析或备份。
  当前 list 接口均分页截断（activities limit≤200，daily days≤90），全量导出是独立需求。
- **F8 教练追问对话**：advice 是一次性文本，用户看完常有追问（"为什么这周要减量""间歇怎么配"），
  只能再点一次重新生成，上下文全丢。升级为携带训练摘要上下文的多轮 Q&A。

## US1 活动数据导出（F7）

- `GET /api/export/activities?format=csv|json`（默认 csv）：导出当前用户全部活动，
  字段以 storage.list_activities 既有展示口径为准（activity_id/start_time/name/sport/
  distance_m/duration_s/avg_hr/max_hr/calories/rpe/feel/training_load 等，不新增采集）
- CSV 首行表头，UTF-8 带 BOM（Excel 直接打开不乱码）；Content-Disposition 带文件名
  `garmin_activities_YYYYMMDD.csv`
- JSON 格式输出 `{"items": [...], "exported_at": ...}`
- 不按 user_id 隔离的导出不允许（复用 auth.current_user，天然隔离）
- pytest：csv 表头与行数、json 结构、空数据导出空表头/空数组、跨用户不串数据

## US2 日汇总导出（F7）

- `GET /api/export/daily?days=180&format=csv|json`（days 上限 366）
- 字段：date/resting_hr/sleep_score/stress_avg/steps/训练相关派生列以 analysis 既有口径为准
- pytest：days 上限钳制、空数据、csv/json 双格式

## US3 Web 前端导出入口（F7）

- dashboard 页加「导出数据」入口：活动 CSV / 日汇总 CSV 两个下载链接
  （`<a href>` 直接触发下载，token 走 query 或复用现有请求头机制，以现有 api.js 为准）
- frontend build 绿
- 边界：小程序不做导出（微信下载链路成本高，本期只做 Web）

## US4 多轮追问接口（F8）

- 新表 `coach_chats`（user_id, id, role(user|assistant), content, created_at）
- `POST /api/coach/chat` `{message}` → 携带「当日 advice 存档的 summary 快照 + 最近 10 轮对话」
  调 LLM，回复落库后返回 `{"reply": ..., "id": ...}`
  - 无历史 advice 时：当场用现有数据现算 summary 作为上下文（不强制先生成 advice）
  - LLM 未配置 400（同现有 advice 行为）；LLM 调用失败 502
  - 沿用 advice_limiter 限流（per_minute=20）；另加按用户按日上限
    `CHAT_DAILY_LIMIT`（config 可调，默认宽松，商业化预留同 plan 配额钩子）
- `GET /api/coach/chat?limit=50`：返回当前用户对话历史（时间升序，limit≤100）
- `DELETE /api/coach/chat`：清空当前用户对话历史
- pytest：首轮（无历史）正常流、携带历史多轮、message 空/超长 400、
  跨用户历史隔离、日限额 429、LLM 未配置/失败 400/502、DELETE 清空

## US5 教练对话前端（F8）

- advice 卡片下方加「追问教练」对话区：消息列表（user/assistant 气泡）+ 输入框 +
  发送按钮（发送中防重复提交）；无 LLM 配置时输入区替换为提示文案
- 对话持久化：进入页面拉 GET 历史；提供「清空对话」按钮（DELETE，二次确认）
- frontend build 绿
- 边界：小程序不做追问对话（本期只做 Web，避免双端 UI 成本翻倍）

## 边界（不做）

- 不做流式输出（v1 同步非流式，60s 超时同现有 LLM 调用）
- 不改动 advice / plan 既有端点行为（追问是独立入口，不覆盖当日 advice 存档）
- 追问不推企业微信 / 不做公众号被动回复升级
- 导出不含轨迹原始 JSON 与 sleep 原始 JSON（只导展示口径字段，隐私面最小化）
- 不做全库备份/定时导出/邮件发送
- 不动 Garmin 同步/绑定主流程；不动课表勾选逻辑

## Gate

1. 用户确认本 PRD → team-architect 出技术方案（docs/architecture-phase5.md）
2. 方案 gate 后 Dev 拆任务（TDD：pytest 全绿 + frontend build 全绿）
