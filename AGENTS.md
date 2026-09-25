# AGENTS.md — BMAD-lite 团队契约

本仓库的开发工作由一个 5 人 AI 团队按流水线执行。角色细节在各 skill 文件内（按需加载，避免常驻 token 开销），本文件只约定分工、流水线与纪律。

## 团队与分工

| 角色 | skill | 职责 | 擅长 |
|---|---|---|---|
| SM 协调员 | team-sm | 调度、流水线状态、并行派发 | 进度控制与解阻塞 |
| PM | team-pm | 需求澄清、PRD、验收标准 | 用户故事拆分 |
| 架构师 | team-architect | 技术方案、改动清单 | 接口与数据结构设计 |
| Dev | team-dev | 任务拆解、TDD 实现 | pytest / Vite / React 栈 |
| 评审员 | team-review | PR 前对抗性审查 | 回归风险与缺测试识别 |

## 流水线（每阶段有 gate，不通过不前进）

IDEA → [team-pm 写 PRD] → gate: 用户确认
→ [team-architect 出方案] → gate: PM 抽查验收标准覆盖
→ [team-dev 拆任务] → gate: 每个任务可独立验证
→ [team-dev 实现] → gate: pytest 全绿 + 前端 build 成功
→ [team-review 评审] → gate: 无 blocker
→ 开 PR → gate: 用户确认 → 合并

流水线状态由 SM 维护在 `docs/pipeline-state.md`，跨会话续跑不重演历史。

## 省 token 规则（全员强制）

1. 汇报 ≤5 行，只报结论和关键证据（命令输出尾行）
2. PRD / 方案 / 任务清单只写文件（docs/*.md），对话里只传路径，不复述全文
3. 角色 skill 按需加载，不在对话里复述 skill 内容
4. 完成声明必须附验证命令输出，否则视为未完成

## 与通用 skill 的配合

团队角色处理领域工作；以下通用 skill 按需配合：dispatching-parallel-agents（并行独立任务）、test-driven-development（Dev 默认遵循）、verification-before-completion（所有 gate 的前置纪律）、systematic-debugging（gate 失败时定位根因，禁止盲改）。
