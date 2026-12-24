# 三期评审记录（REVIEW gate）

范围: ac5cc1b..7d0a832（T1-T6）。立场: 对抗性审查，只报 blocker。

## Blocker（已修复，复查通过）

1. `backend/app/push.py alert_sync_failure`: wecom.send_text 网络异常会向上抛，
   把 /api/sync 的 502 响应变成 500（旁路能力污染主流程）。修复: try/except 兜底返回 False；
   补 test_alert_swallows_send_error。
2. `backend/app/analysis.py recovery_score`: RHR 基线误用全部历史行（接口 days 可达 60），
   与「vs 近7天」口径不符。修复: 基线收窄为近 7 天（不含今天）；
   补 test_recovery_score_baseline_uses_last_7_days_only。

## Open questions（不阻塞）

- 定时任务用进程本地时区推 07:30，容器需保证 TZ=Asia/Shanghai（compose 单 backend，当前OK）。
- 前端恢复度折线在数据缺失日会跨缺口连线（视觉小瑕疵，数据正常时无影响）。

## Test gaps

- 分享卡 canvas 绘制只能在微信开发者工具真机预览（纯函数文案组装已覆盖）。

结论: 修复后 pytest 96 全绿 / miniprogram logic 11 全绿 / frontend build 绿，批准进入 PR。
