# 五期技术方案：数据导出 + 教练追问对话

对应 PRD: docs/prd-phase5.md（已确认）。任务粒度每个 ≤2 天。

## 方案概述

- **导出**：不新增接口框架负担，Web 端用原生 `<a href>` 下载（同源部署，无需 fetch/blob）；
  序列化做纯函数（csv 构建可单测），storage 加"全量不按 limit 截断"的查询函数。
- **追问**：复用 advice 链路模式——LLM 单调用非流式，上下文 = 当日 advice 存档的 summary
  快照（无则现算）+ 最近 10 轮 coach_chats 历史；按用户按日配额钩子同 plan 的 meta 计数模式。
- 不引入新依赖。

## 改动清单

| 文件 | 改什么 | 覆盖验收 |
|---|---|---|
| backend/app/storage.py | 新表 coach_chats(user_id, id INTEGER PK AUTOINCREMENT, role TEXT, content TEXT, created_at TEXT)；`save_chat(db, user_id, role, content)`、`list_chats(db, user_id, limit=50)`（时间升序）、`clear_chats(db, user_id)`；`list_activities_all(db, user_id)`（同 list_activities 列、去掉 LIMIT/OFFSET，保留 EXCLUDED_SPORTS 口径）、`list_daily_range(db, user_id, days)`（升序、≤366） | US1/US2/US4 |
| backend/app/exporting.py（新） | 纯函数 `activities_csv(rows) / daily_csv(rows)`（csv 模块 + io.StringIO，UTF-8 BOM 在响应头处理）、`export_payload(rows, format) -> (body, media_type, filename)`；列口径 = list_activities/list_daily 展示字段，不导 raw_json/track/detail | US1/US2 |
| backend/app/config.py | `CHAT_DAILY_LIMIT`（默认 50，按用户按日，配额钩子） | US4 |
| backend/app/coach.py | `CHAT_SYSTEM_PROMPT`（基于 SYSTEM_PROMPT 追加：多轮追问角色、回答简短可执行、不重复摘要全文）；`get_chat_reply(summary, history, message) -> str`（messages=[system, user(摘要), ...history 截最近 10 轮, user(message)]） | US4 |
| backend/app/main.py | `GET /api/export/activities?format=csv|json`（默认 csv；Response 带 BOM/media_type/Content-Disposition 文件名 garmin_activities_YYYYMMDD）；`GET /api/export/daily?days=180&format=`（days 钳 ≤366）；`POST /api/coach/chat`（advice_limiter 限流 + `_chat_quota` meta 计数 `chat:{user_id}:{date}` 超限 429；message 空或 >2000 字符 400；LLM 未配置 400/调用失败 502；上下文：先取当日 advice 存档 summary，无则 list_activities(200)+list_daily(30)+summarize 现算，落库 user+assistant 两条）；`GET /api/coach/chat?limit=`（≤100，升序）；`DELETE /api/coach/chat`（204） | US1/US2/US4 |
| frontend/src/api.js | `sendChat(message)/chatHistory()/clearChat()` 封装 | US5 |
| frontend/src/App.jsx | ① dashboard 加「导出数据」区块：活动 CSV、日汇总 CSV 两个 `<a href download>` 直链；② advice 卡片下加「追问教练」对话区：历史气泡、输入框、发送（pending 防重）、清空按钮（confirm 二次确认）、health.llm_configured=false 时输入区换提示文案 | US3/US5 |

## 接口/数据结构变化

- GET /api/export/activities → `text/csv`（BOM）或 `{"items":[...],"exported_at":...}`
- GET /api/export/daily?days=N → 同上；days 默认 180，钳制上限 366
- POST /api/coach/chat `{message}` → `{"reply": "...", "user_id?": 否}` → `{"reply": str}`（user/assistant 各落库一行）
- GET /api/coach/chat?limit=50 → `{"items": [{id, role, content, created_at}]}` 时间升序
- DELETE /api/coach/chat → 204
- 导出 CSV 列：
  - activities: activity_id,start_time,name,sport,distance_m,duration_s,avg_hr,max_hr,calories,rpe,feel,training_load,aerobic_te,anaerobic_te,te_label,avg_cadence,elevation_gain
  - daily: date,steps,resting_hr,stress_avg,sleep_score

## 风险与决策

- CSV BOM 放响应 body 前缀（`\ufeff`），非文件层：浏览器下载与 pytest 断言都简单
- 导出走查询层新函数而非复用 list_activities：list 接口的 LIMIT/排除口径是给 UI 的，导出全量但保持 EXCLUDED_SPORTS 过滤（非训练类运动延续现有统计口径，不扩大暴露面）
- 追问上下文用"当日 advice 存档 summary"而非每次现算：与 advice 语义一致、省 LLM token；当日无 advice 才现算
- 历史截最近 10 轮（20 条）而非全量塞 prompt：控 token；更多历史前端可查但 LLM 只看窗口
- coach_chats 不做会话分表（单用户单线程，清空即重开；放弃多会话模型，YAGNI）
- 配额钩子 meta 按日计数，同 plan 模式（持久、可测，商业化再替换）
- Web 端 `<a href>` 直链下载可行：api.js 无鉴权头（本地/ Web 匿名同源），nginx 同源代理；将来鉴权收紧时改 fetch+blob，不在本期预埋

## 任务拆分（Dev gate：每个可独立验证）

- T1 storage：coach_chats CRUD + list_activities_all/list_daily_range + pytest（CRUD/升序/隔离/上限）
- T2 exporting.py 纯函数 + pytest（csv 表头/行/BOM 由路由层测、json 结构、空数据）
- T3 main.py 两个导出路由 + pytest（csv/json、空表、文件名头、days 钳制、跨用户）
- T4 coach.py get_chat_reply + CHAT_SYSTEM_PROMPT（mock httpx）+ pytest；main.py 三个 chat 路由 + 配额 + pytest（首轮/多轮/400/429/502/隔离/清空）
- T5 前端：导出入口 + 对话区 UI + api.js，build 绿

## 测试策略

- 新增：T1–T4 全部；追问路由 mock coach.get_chat_reply
- 回归：现有 115 pytest 全绿；frontend build 绿；miniprogram logic 15 passed 不回归（本期不动小程序）
