# 新功能候选与三期规划（草案，待用户确认范围）

状态: IDEA 阶段产出（PM）。确认候选后按流水线走：PM 细化 PRD → 架构方案 → Dev 实现 → 评审。

## 现状盘点（依据）

- 后端 API（main.py）：sync / activities / daily / analysis(summary, weekly-trend) / coach(advice, calendar) / garmin bind
- 分析维度（analysis.py）：周跑量、配速趋势、HR 区间分布、平均 RPE、平均静息心率、平均睡眠分
- 已落库但未利用的数据：sleep 原始 JSON（时长、阶段）、stress_avg、steps（storage.py daily_summaries）
- 前端：单页 App.jsx，dashboard + calendar 两个 tab
- 小程序：activity-detail / bind / calendar / dashboard 四页
- 企业微信 bot：仅 S0 管理员通道，无主动推送

## 候选新功能（按价值/成本排序）

| # | 功能 | 说明 | 改动面 | 估期 |
|---|------|------|--------|------|
| F1 | 恢复度面板 | 睡眠时长/阶段、压力、静息心率趋势图 + 「今日恢复」评分；数据已在库，只读聚合 + 前端图表 | analysis + frontend + 小程序 dashboard | 1-2 天 |
| F2 | 训练计划（课表） | 教练建议升级为结构化周计划（类型/距离/配速区间），落库可勾选完成；advice_calendar 已有日历基础 | coach + storage + 前端 calendar + 小程序 | 3-5 天 |
| F3 | 周报分享卡片 | 周摘要渲染成图片卡片，小程序保存/转发；利于自传播 | 小程序 canvas + analysis 周报接口 | 1-2 天 |
| F4 | 企业微信定时推送 | 每日恢复摘要/同步失败告警推给 owner；wecom bot 已通，加 APScheduler 定时任务 | wecom + 调度 + 配置 | 1 天 |
| F5 | 手动补录训练 | 无 Garmin 记录的力量训练/其他运动手动录入，纳入周量统计；需新表 + 增删改接口 | storage + main + 双前端 | 2 天 |
| F6 | 多运动支持 | 骑行/游泳等非跑步活动的专项趋势（当前 pace_trend 仅 running）；逐运动 summary | analysis + 前端 | 1-2 天 |
| F7 | 数据导出 | 活动/日汇总导出 CSV 或 JSON | main + 前端按钮 | 0.5 天 |
| F8 | 教练追问对话 | advice 从一次性生成升级为多轮 Q&A（携带 summary 上下文） | coach + main + 前端 | 2 天 |

## 建议

- 三期首推组合 **F1 + F3 + F4**：数据已在库、成本最低、用户可感知度最高（看得见的恢复面板 + 可分享的周报 + 主动触达）。
- F2 单独成四期，与「付费/配额」预留（user_id 已就绪）一起评估。
- F5/F6 视真实用户反馈再排。

## 下一步（流水线）

1. 用户确认候选范围（本文件 gate）
2. PM 将确认项细化为 PRD（docs/prd-phase3.md，含验收标准）
3. team-architect 出方案 → Dev 拆任务 → 实现 → 评审
