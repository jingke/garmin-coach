# TODO

## 待修复（来自 PR #2 review）

- [x] **coach prompt 中 RPE 刻度描述矛盾**（P3，`backend/app/coach.py`）
      SYSTEM_PROMPT 同一句里既写「平均 RPE（主观疲劳感 1-10）」又写「Garmin 内部刻度原始值」。
      实际落库的是原始值（实测出现 10/20），LLM 可能按错误刻度解读。应删去「1-10」断言，
      统一为原始刻度描述。✅ 已修复

- [x] **sync_all 每次同步新建 3 个客户端实例**（P3，`backend/app/service.py`）
      `sync_activities` / `sync_activity_details` / `sync_daily` 各自调用 `get_client()`，
      每次 `login(token_dir)` 都可能触发 DI token 过期检查甚至网络刷新。
      可在 `sync_all` 里建一个 client 传下去，减少与 Garmin 的握手次数。✅ 已修复

## 测试缺口

- [x] `sync_activity_details` 的失败计数与容错路径没有 service 层测试
      （目前只覆盖 storage/analysis 纯函数层），可 mock client 补一个用例。✅ 已补（tests/test_service.py，3 个用例）
