# 微信小程序 技术方案

## 方案概述

后端复用现有 FastAPI，新增 `auth.py` 鉴权模块（微信登录 + HMAC token + 首个 openid 绑定），用 `AUTH_ENABLED` 开关保护全部 API；小程序端用**原生框架**（WXML/WXSS/JS，零构建工具）在 `miniprogram/` 目录复刻 Web 版两个页面。无数据库 schema 变更（openid 存 meta 表）。

## 改动清单

| 文件 | 改动 |
|---|---|
| backend/app/auth.py | 新增：code 换 openid（微信 API）、token 签发/校验、首个 openid 绑定、FastAPI 依赖注入 |
| backend/app/config.py | 新增 `WECHAT_APPID` / `WECHAT_SECRET` / `AUTH_SECRET` / `AUTH_ENABLED` 环境变量 |
| backend/app/main.py | app 级 `Depends(require_auth)`（白名单：health、wechat/login）；新增 `POST /api/wechat/login` |
| backend/tests/test_auth.py | 新增：token 签发/校验、登录流程（mock 微信 API）、401/403、开关关闭时放行 |
| miniprogram/app.js / app.json / app.wxss / config.js | 新建：登录流程、request 封装（自动带 token）、tabBar、暗色主题 |
| miniprogram/pages/dashboard/ | 新建：统计卡片、活动列表、生成建议、同步按钮 |
| miniprogram/pages/calendar/ | 新建：月历 + W 周数列、建议标记、点按底部弹层显示建议 |
| docs/deploy.md | 新增：HTTPS/备案域名/合法域名/环境变量部署清单 |

## 接口/数据结构变化

- `POST /api/wechat/login` body `{code}` → 200 `{token}`；400 无效 code；403 非绑定用户；503 后端未配置微信参数
- 其余全部 `/api/*`（白名单除外）需 `Authorization: Bearer <token>`，仅 `AUTH_ENABLED=true` 时强制
- token 格式：`v1.<b64url(json{o,e})>.<HMAC-SHA256 签名>`，有效期 30 天，标准库实现无新依赖

## 风险与决策

- **Web 端零影响**：`AUTH_ENABLED` 默认 false，本地开发和现有测试行为不变（放弃方案：Web 端也加登录，超出 PRD 边界）
- **不引 JWT 库**：HMAC-SHA256 手写 ~30 行（放弃方案：PyJWT/itsdangerous，省依赖省 token）
- **首个 openid 自动绑定**：存 meta 表 `wechat_openid`，换微信登录返回 403（放弃方案：配置文件手写 openid，多一步操作）
- **wx.login code 一次性且 5 分钟有效**：登录失败必须重新 `wx.login` 拿新 code，不能重试旧 code
- 合法域名要求 HTTPS + 备案是部署前提，不属于代码风险，见 docs/deploy.md

## 测试策略

- 新增 `test_auth.py`：mock 微信 jscode2session 响应，覆盖登录成功/非法 code/未授权 openid/伪造 token/开关关闭放行
- 回归：现有 24 个测试必须全绿（开关默认关，不受影响）
- 小程序端无 CI 手段，微信开发者工具人工按 PRD 验收标准走查

## 任务清单

| # | 任务 | 改动文件 | 验证命令 | 规模 |
|---|---|---|---|---|
| T1 | 后端鉴权模块 + 配置 | auth.py、config.py | `pytest tests/test_auth.py -q` | S |
| T2 | 登录路由 + 全局限鉴挂载 | main.py | `pytest -q`（全量回归） | S |
| T3 | 鉴权测试 | tests/test_auth.py | 同 T1 | S |
| T4 | 小程序骨架 | miniprogram/app.*、config.js | 开发者工具编译通过 | S |
| T5 | 仪表盘页 | miniprogram/pages/dashboard/ | 开发者工具走查 US2/US3/US5 | M |
| T6 | 建议日历页 | miniprogram/pages/calendar/ | 开发者工具走查 US4 | M |
| T7 | 部署文档 | docs/deploy.md | 人工核对 | S |

依赖关系：T1→T2→T3 顺序；T4→T5/T6 顺序；T5 与 T6 无共享状态 `[parallel]`；T7 任意时点。每个任务独立可验证。
