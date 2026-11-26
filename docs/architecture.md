# 二期多用户自助绑定 架构方案

## 方案概述
业务表加 `user_id` 维度（daily/advice 重建为复合主键），新增 `user_bindings`
表记录绑定状态；Garmin token 按用户分目录存储（复用 garminconnect tokenstore
文件机制）；auth 放开为「任意 openid 可用」，路由经依赖注入拿当前用户；
小程序加绑定页并在未绑定时引导。

## 改动清单

| 文件 | 改什么 |
|---|---|
| backend/app/config.py | 新增 `GARMIN_TOKENS_ROOT`（默认 `~/.garmin-coach/tokens`，其下按 openid 分目录）；`ANON_USER="local-user"` |
| backend/app/storage.py | 三表加 user_id：activities 加列+索引；daily_summaries/advice 重建为 `(user_id, date)` 复合主键并回填存量（user_id=meta wechat_openid，无则 ANON_USER）；新增 `user_bindings(user_id PK, email, bound_at)`；所有读写函数加 `user_id` 形参（默认 ANON_USER，旧测试零改动） |
| backend/app/garmin_client.py | `get_client(user_id)`：token 目录改为 root/<openid>；目录不存在/无 token 抛 `NotBoundError`；CN patch、跳过 mobile 策略不变 |
| backend/app/auth.py | 删除「首个 openid 绑定为唯一 owner」403 逻辑；新增 FastAPI 依赖 `current_user(request)->str`（AUTH_ENABLED=false 时返回 ANON_USER）；存量 owner 仍作企业微信通道的 user_id |
| backend/app/service.py | `sync_all/sync_activities/sync_daily/sync_activity_details/sync_activity_tracks` 全部加 `user_id` 透传到 storage |
| backend/app/main.py | 数据路由全部注入 `current_user` 并下传；新增 `POST /api/garmin/bind`（run_in_threadpool 登录，成功写 user_bindings，密码即用即弃）、`GET /api/garmin/bind`（状态+邮箱）、`DELETE /api/garmin/bind`（删 token 目录+bindings 行）；`/api/sync` 未绑定返回 428；企业微信通道内部解析 owner openid 作为 user_id |
| miniprogram/app.json + pages/bind/* | 新绑定页（邮箱/密码表单、绑定状态、解绑二次确认） |
| miniprogram/utils/api.js | 加 `bindGarmin/getBindStatus/unbindGarmin` |
| miniprogram/pages/dashboard、dailies | onShow 查绑定状态：未绑定显示引导卡片跳绑定页，同步按钮禁用 |

## 接口/数据结构变化
- `POST /api/garmin/bind {email,password}` → 200 `{bound:true}`；401 凭证错误；
  403 需 2FA/风控（提示官网解锁）；502 网络失败。409 已绑定。
- `GET /api/garmin/bind` → `{bound:bool, email?:str}`；`DELETE` → 204。
- `/api/sync` 未绑定 → 428 `{detail:"请先在「我的」页绑定 Garmin 账号"}`。
- 表：activities +user_id TEXT+索引；daily_summaries/advice 主键改
  `(user_id, date)`；新表 user_bindings。迁移在 `init_db` 内幂等完成。

## 风险与决策
- token 选「按用户文件目录」而非 DB blob：garminconnect 原生写文件，零改动；
  放弃 DB 存储（需自实现 tokenstore 序列化，收益小）。
- 密码不落库、不进日志；只存 email（user_bindings）用于状态展示。
- Garmin 登录是阻塞网络调用，必须 run_in_threadpool，避免卡 event loop。
- 存量单 token 目录（GARMIN_TOKEN_DIR 旧文件）迁移到 owner 用户目录，保证
  现有部署升级后无需重新登录。

## 测试策略
- 新增 tests/test_multiuser.py：双用户写入/读取隔离、跨用户访问 404、
  旧库迁移回填 user_id、bind 成功/凭证错/网络错（mock garminconnect）、
  sync 未绑定 428、第二个 openid 登录不再 403。
- 现有 67 个测试因 user_id 默认值保持全绿；前端 `npm run build` 不变。

## 任务清单（PLAN）
- T1 storage：user_bindings 表 + 三表 user_id 迁移与读写函数签名
- T2 config + garmin_client：GARMIN_TOKENS_ROOT、get_client(user_id)、NotBoundError
- T3 auth：放开 owner 限制 + current_user 依赖
- T4 main/service：bind 三接口 + 路由注入 user_id + sync 428
- T5 小程序：绑定页 + api.js + 未绑定引导
- T6 测试：test_multiuser.py 全量用例 + 旧测试全绿
