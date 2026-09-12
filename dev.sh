#!/usr/bin/env bash
# Garmin Coach 一键启动：后端 (FastAPI:8000) + 前端 (Vite:5173)
# Ctrl+C 同时停掉两个进程
set -euo pipefail
cd "$(dirname "$0")"

[ -d .venv ] || { echo "错误：未找到 .venv，请先运行 ./setup.sh"; exit 1; }
[ -f backend/.env ] || { echo "错误：未找到 backend/.env，请从 backend/.env.example 复制并填写"; exit 1; }
[ -d frontend/node_modules ] || { echo "错误：前端依赖未安装，请先运行 ./setup.sh"; exit 1; }

cleanup() {
  echo ""
  echo "正在停止服务..."
  kill "$BACKEND_PID" "$FRONTEND_PID" 2>/dev/null || true
}
trap cleanup INT TERM EXIT

(cd backend && ../.venv/bin/uvicorn app.main:app --reload --port 8000) &
BACKEND_PID=$!

(cd frontend && npm run dev) &
FRONTEND_PID=$!

echo "后端 API:  http://localhost:8000  (文档: http://localhost:8000/docs)"
echo "前端界面:  http://localhost:5173"
echo "按 Ctrl+C 停止全部服务"

wait
