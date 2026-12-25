# 四期评审：训练计划（课表）

范围: `git diff main...HEAD`（feature/phase4-training-plan，14 文件 +918/-3）
输入: docs/prd-phase4.md 验收标准

## Blocker

无。对抗性核查过的点（均非问题）：

- storage.py `update_plan_status`/`get_plan`：多计划重叠时按 week_start DESC 取新，
  窗口 [week_start, +7) 边界含头不含尾，有测试覆盖
- main.py `_plan_regen_quota`（295-303）：配额计数在 LLM 调用前自增，LLM 502 也耗一次
  配额 —— 防刷设计如此，非 bug；429 无 Retry-After 头与 ratelimit 模块不一致但无害
- main.py `coach_plan` 降级路径：parse 失败 → 文本建议存 advice 表返回 plan:null，
  双 LLM 调用（get_plan 失败后 get_advice）失败时 502 文案准确
- coach.py `parse_plan`：日期窗口 today..today+6、type 枚举、distance 强转失败整表
  拒绝，均 pytest 覆盖
- analysis.py `plan_completion`：actual_km 口径与 distance_km 一致（含全部运动类型），
  纯函数无 IO
- App.jsx `WeekPlan`：降级后旧课表视觉清空但库中仍在（下次 GET 恢复），可接受

## Open questions

1. 课表生成消耗 LLM 额度且失败也计配额，商业化接真实配额时是否改为「成功才计费」？
2. LLM 输出重复 date 的条目时 UI key 冲突（React/wxml 均按 date 作 key），
   当前依赖 parse 不查重 —— 是否需要 parse_plan 拒绝重复日期？（现状不报错仅警告）

## Test gaps

- LLM 真实输出格式未端到端联调（单测用固定 JSON 文本）；上线前建议用真实 LLM 跑一次
  POST /api/coach/plan 观察 parse 通过率

## 结论

批准进入 PR 环节。验证证据：

- `pytest`: 115 passed（原 96 + 新增 19）
- `frontend build`: ✓ built
- `miniprogram logic`: 15 passed（原 11 + 新增 4）
