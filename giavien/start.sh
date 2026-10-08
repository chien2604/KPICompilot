#!/usr/bin/env bash

set -e

PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"

# Kích hoạt Conda
source "$(conda info --base)/etc/profile.d/conda.sh"
conda activate kpi

# Chạy Backend
cd "$PROJECT_DIR/backend"
python main.py > "$PROJECT_DIR/backend.log" 2>&1 &
BACKEND_PID=$!

# Chạy Frontend
cd "$PROJECT_DIR/frontend"
npm run dev -- --host 0.0.0.0 > "$PROJECT_DIR/frontend.log" 2>&1 &
FRONTEND_PID=$!

echo "Backend PID: $BACKEND_PID"
echo "Frontend PID: $FRONTEND_PID"
echo "Backend log: $PROJECT_DIR/backend.log"
echo "Frontend log: $PROJECT_DIR/frontend.log"

# Giữ script chạy và dừng hai tiến trình khi nhấn Ctrl+C
trap 'kill "$BACKEND_PID" "$FRONTEND_PID" 2>/dev/null || true' EXIT
wait