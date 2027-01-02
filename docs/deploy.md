# 微信小程序部署清单

## 1. 小程序账号

- 微信公众平台注册小程序（个人主体即可），拿 AppID / AppSecret
- 路径：开发 → 开发管理 → 开发设置

## 2. 后端部署

- 公网服务器 + 已备案域名 + HTTPS，例如 `https://garmin.example.com`
- `backend/.env` 增加：

```
WECHAT_APPID=你的AppID
WECHAT_SECRET=你的AppSecret
AUTH_SECRET=<openssl rand -hex 32 生成>
AUTH_ENABLED=true
```

- 启动：`cd backend && uvicorn app.main:app --host 0.0.0.0 --port 8000`

## 3. 小程序后台配置

- 开发 → 开发管理 → 服务器域名 → request 合法域名：添加 `https://garmin.example.com`
- 开发者工具里"不校验合法域名"仅用于开发调试
- 本机固化方式：开发者工具「详情 → 本地设置」勾选一次即可，设置持久化到
  `project.private.config.json`（已 gitignore，随分支切换不丢）；
  不要把 `urlCheck:false` 写入共享的 `project.config.json`（会连带提示
  "工具未校验合法域名…"，且绕过校验的设置不应入库）

### 开发环境 console 三条警告归因（工具侧噪音，项目代码无法消除）

1. `配置中关闭合法域名…` / `工具未校验合法域名…`
   勾选"不校验合法域名"后工具必然打印：实测开启校验时模拟器对
   127.0.0.1 / localhost / 局域网 IP 一律 `request:fail url not in domain list`，
   即本地联调必须关闭校验，此提示是联调开关的固定代价，无害。
2. `WAAutoService.js` / `WAServiceMainContext.js` `was preloaded using link preload…`
   开发者工具 3.18.1 自身注入的 preload 标签触发 Chromium 警告（微信开放社区
   已知问题）；项目内无 HTML/预加载代码。处置：升级工具版本，或在 console
   过滤 `preloaded using link preload`。

## 4. 小程序配置与预览

- 把 `miniprogram/config.js` 的 `baseUrl` 改为 `https://garmin.example.com`
- 微信开发者工具导入 `miniprogram/` 目录，编译预览

## 5. 验收

- 首次打开自动完成微信登录（首个微信自动绑定）
- 换另一个微信账号打开 → 提示"未授权使用"
- 仪表盘数据与 Web 版一致；日历可切换月份、点按日期看建议
