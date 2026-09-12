#!/usr/bin/env bash
# Garmin Coach 一键安装：创建 venv + 装 Python/Node 依赖
set -euo pipefail
cd "$(dirname "$0")"

PYTHON=$(command -v python3.13 || command -v python3.12 || command -v python3.11 || command -v python3)
echo "使用 $PYTHON ($($PYTHON --version))"

# 国内镜像源（清华 TUNA），避免 pypi.org 连接被干扰
PIP_MIRROR="https://pypi.tuna.tsinghua.edu.cn/simple"

$PYTHON -m venv .venv
.venv/bin/pip install --index-url "$PIP_MIRROR" --upgrade pip
.venv/bin/pip install --index-url "$PIP_MIRROR" -r backend/requirements.txt

(cd frontend && npm install)

[ -f backend/.env ] || cp backend/.env.example backend/.env

echo ""
echo "安装完成。接下来："
echo "  1. 编辑 backend/.env 填入 Garmin 账号和 LLM_API_KEY"
echo "  2. 跑测试：cd backend && ../.venv/bin/pytest"
echo "  3. 启动后端：cd backend && ../.venv/bin/uvicorn app.main:app --reload --port 8000"
echo "  4. 启动前端：cd frontend && npm run dev"
