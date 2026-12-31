# 五期评审：数据导出 + 教练追问对话

范围: 未提交改动（8 后端/前端文件 + 4 测试文件，F7+F8）
方法: bmad-code-review 双层并行 —— Blind Hunter（对抗性 14 findings）+
Edge Case Hunter（边界 18 findings），合并去重后 22 项，逐项读码 triage。
输入: docs/prd-phase5.md + docs/architecture-phase5.md

## Blocker

无。

## 已修复（15 项 patch，TDD：先红后绿）

**high**
1. JSON 导出无 Content-Disposition + `<a>` 无 download → 点 JSON 链接跳离 SPA 拿不到文件。
   修复：两种格式均下发 attachment 文件名头，前端 4 链接补 download。
2. chat 配额在 LLM 调用前自增 → 502/重试白扣每日额度。修复：预检-成功后扣减分离。

**medium**
3. 首轮 summary 现算在 try 外，storage 异常 → 裸 500；移入 try 归 502。
4. LLM 成功但 save_chat 落库失败 → 500 且用户消息悬空；现容错返回回复。
5. CSV 公式注入：单元格前导 =+-@ 加 ' 中和（活动名来自用户自己的 Garmin 数据，防御表格软件）。
6. 并发交错残留的历史窗口不校验角色 → LLM 可能拒收；get_chat_reply 归一化
   （裁头部悬空 assistant / 尾部悬空 user）。
7. POST /api/coach/chat 响应补 id（PRD US4 一致性，save_chat 返回 lastrowid）。

**low**
8. 前端发送防重闭包竞态（同 tick 双击双发）→ inflightRef 同步守卫。
9. 中文 IME 组词中 Enter 误发 → e.nativeEvent.isComposing 守卫。
10. 发送失败盲删乐观消息 → 改重拉服务端历史。
11. chatHistory 非数组崩溃 → Array.isArray 防御。
12. coach_chats 无 user_id 索引 → init_db 补 idx_chats_user。
13. list_daily_range/list_chats 非正 LIMIT 拖全表 → 入口 max(1,...) 钳制。
14. 导出列清单复制粘贴 → 抽 ACTIVITY_LIST_COLUMNS 常量双查询共用。
15. exporting.py docstring 游离引号；export_payload 未知 kind 抛 ValueError 替代 KeyError。
另：PRD US1 字段枚举与实现对齐（distance_m/duration_s，去掉草稿阶段的 distance_km/avg_pace）。

## Defer（6 项，非本期引入或需产品决策）

- Web 端 AUTH_ENABLED=true 时 api.js/导出链接 401：全站既有约束，方案已记录取舍
  （将来鉴权收紧时导出改 fetch+blob）
- 并发同用户追问交错污染 transcript：与 advice 端点同款既有模式，个人工具概率低，
  记录为已知限制（商业化多用户时再上 per-user 锁）
- coach_chats 只增不减、配额 meta key 按日累积：保留期清理属产品决策，follow-up
- config int() 解析风格（CHAT_DAILY_LIMIT 与 PLAN_REGEN_LIMIT 一致，env 属运维输入）
- 测试模块 main.DB import 期劫持：全仓库既有模式
- LLM 异常文本透传 UI：与既有 advice 端点一致

## Dismiss（噪声，逐项核码确认）

- PRD 导出字段"三方漂移"：PRD 原文有"以 list_activities 既有字段为准"限定词，实现合规
- days=999 静默钳 366 应返 4xx：PRD/方案明确"钳制"语义，测试锁定
- save_chat 时间注入 seam 不一致：save_advice 等 5 处同款函数内导入，误报
- "前端 build 未验证"：评审者环境限制，我方实测 build 绿

## 验证证据

- backend: pytest 157 passed（115 → 五期 32+10 评审回归）
- frontend: build 绿；miniprogram logic 15 passed（本期未改动）
- 顺手修复既有时间炸弹 test_weekly_report_endpoint（写死 2026-12-23 过期，
  改动态当天，与本期无关但挡 gate）
