#!/usr/bin/env bash
# SPOT Web 服务启动脚本（前台运行，供 systemd 或手动调试使用）
# 用法：./deploy/linux/start.sh
set -euo pipefail

# 项目根目录 = 本脚本所在目录的上两级
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

# 读取 .env（仅 KEY=VALUE，忽略注释与空行）
ENV_FILE="$ROOT/deploy/linux/.env"
if [ ! -f "$ENV_FILE" ]; then
  echo "[ERROR] 未找到 $ENV_FILE" >&2
  echo "        请先执行: cp deploy/linux/.env.example deploy/linux/.env" >&2
  exit 1
fi
set -a
# shellcheck disable=SC1090
source "$ENV_FILE"
set +a

HOST="${SPOT_HOST:-127.0.0.1}"
PORT="${SPOT_PORT:-8080}"
PY="$ROOT/.venv/bin/python"
if [ ! -x "$PY" ]; then
  PY="$(command -v python3)"
fi

echo "[SPOT] root=$ROOT  version=$(cd "$ROOT" && "$PY" -c "import sys;sys.path.insert(0,'src');import paths;print(paths.APP_VERSION)" 2>/dev/null || echo '?')"
echo "[SPOT] listening on http://${HOST}:${PORT}"
exec "$PY" src/web_app.py --host "$HOST" --port "$PORT"
