# Garmin Coach

佳明手表数据下载 + AI 训练建议。

架构：
- `backend/` — FastAPI + SQLite + garminconnect（数据拉取）+ OpenAI 兼容 LLM（建议生成）
- `frontend/` — React 19 + Vite + Tailwind CSS 4
- `docs/api.md` — REST API 契约（将来的 Android/iOS 客户端复用同一套接口）

## 快速开始

```bash
# 1. 安装依赖（或运行 ./setup.sh）
cd backend
python3 -m venv ../.venv
../.venv/bin/pip install -r requirements.txt

cd ../frontend
npm install

# 2. 配置
cp backend/.env.example backend/.env
# 编辑 backend/.env：填 Garmin 账号密码；可选填 LLM_API_KEY
# 中国区佳明账号记得设 GARMIN_IS_CN=true

# 3. 测试
cd backend && ../.venv/bin/pytest

# 4. 一键启动（前后端同时起，Ctrl+C 一起停）
./dev.sh
# 打开 http://localhost:5173
```

首次使用：打开前端，点「同步 Garmin 数据」，首次登录后 token 缓存在
`~/.garmin-coach/tokens/`，之后无需重复登录。

## 容器部署（podman / docker）

日常开发用 `./dev.sh`；部署或演示用容器：

```bash
# 确保 backend/.env 已填好（compose 直接复用它）
podman compose up -d --build   # 或 docker compose up -d --build
# 打开 http://localhost:8080

podman compose logs -f         # 看日志
podman compose down            # 停止
```

- 前端容器内 nginx 托管静态文件并把 /api 反代到后端，同源无 CORS 问题
- SQLite 数据和 Garmin token 分别在 garmin-data / garmin-tokens 两个卷里持久化
- 基础镜像走 docker.m.daocloud.io 加速，pip/npm 走国内源

## 注意

- garminconnect 是非官方接口，频繁同步会触发 Garmin 限流甚至封号，建议每天 ≤ 3 次
- `.env` 含账号密码，已在 .gitignore 中，切勿提交
- 需要 Python 3.10+（推荐 3.12+）
