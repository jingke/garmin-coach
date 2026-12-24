# 三期 PRD：恢复度面板 + 周报分享卡片 + 企业微信定时推送

状态: PM 草案，待用户确认（确认后进 team-architect 出方案）。
候选来源: docs/plan-new-features.md（已确认 F1+F3+F4）。

## F1 恢复度面板

背景: daily_summaries 已落库 sleep 原始 JSON（stats+sleep，含 dailySleepDTO）、
stress_avg、resting_hr、steps，但分析端只用了平均睡眠分/平均 RHR。

### US1.1 恢复度聚合接口
- `GET /api/analysis/recovery?days=14`：返回逐日 resting_hr / sleep_score /
  睡眠时长(分钟，从 raw_json 解析) / stress_avg / steps，外加「今日恢复」评分
  （规则评分：睡眠分、RHR 相对 7 日均值偏移、压力三因子加权，纯函数实现）
- 评分与解析逻辑放 analysis.py 纯函数，pytest 覆盖：正常解析、raw_json 缺字段容错、
  数据不足返回 null 而非报错
- 按 user_id 过滤（复用 auth.current_user），无数据返回空结构 200

### US1.2 前端 dashboard 恢复度区块
- App.jsx dashboard 新增「恢复度」区块：近 14 天 RHR/睡眠/压力折线（轻量 SVG 或
  现有图表方式，不引重依赖）+ 今日恢复评分卡片
- 数据缺失时区块显示友好空态，不报错不空白

### US1.3 小程序 dashboard 恢复度区块
- dashboard.wxml 同款区块（评分卡 + 简版趋势），复用同一接口
- miniprogram logic 单测同步补

## F3 周报分享卡片

### US3.1 周报数据接口
- `GET /api/analysis/weekly-report`：本周跑量/时长/配速趋势环比/睡眠均分/RPE，
  结构化 JSON（分享卡渲染的数据源，不写死文案进后端）
- 本周跨月/跨年边界、本周无数据两种场景有 pytest

### US3.2 小程序分享卡
- calendar 或 dashboard 页加「生成周报」：canvas 绘制卡片（数据+固定版式），
  wx.saveImageToPhotosAlbum 保存 + onShareAppMessage 转发
- 卡片纯前端渲染，后端只出数据；开发者工具可预览

## F4 企业微信定时推送

背景: wecom.send_text 已通（S0 验证过应用消息推送），目前只响应式收发。

### US4.1 每日恢复摘要推送
- 后台定时任务（APScheduler 或 asyncio task，架构阶段定）：每天 07:30 向 owner
  推送昨日恢复摘要（评分+睡眠+RHR）；无数据时推「暂无数据，请先同步」
- 开关走 config 环境变量（WECOM_DAILY_PUSH=true/false），默认关
- pytest：mock send_text，验证触发逻辑与文案组装

### US4.2 同步失败告警
- /api/sync 失败时（非用户凭证问题）顺带推一条告警给 owner；同类失败 30 分钟内
  去重不轰炸
- pytest：成功不推、失败推、去重逻辑

## 边界（不做）
- 不引入图表库重依赖（ECharts 等），趋势图用轻量自绘
- 不改绑定/同步主流程；不动 coach 建议逻辑
- 推送仅 owner（多用户推送留待商业化阶段）
- 分享卡不做后端生成图片

## Gate
1. 用户确认本 PRD → team-architect 出技术方案（docs/architecture-phase3.md）
2. 方案 gate 后 Dev 拆任务（TDD，pytest 全绿 + frontend build + miniprogram logic 全绿）
