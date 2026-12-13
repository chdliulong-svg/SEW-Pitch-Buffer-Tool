#!/usr/bin/env bash
# SPOT Web 服务一键安装（Linux）
# 用法：sudo bash deploy/linux/install.sh
# 会做：建 spot 用户 → 建虚拟环境 → 装依赖 → 建可写目录 → 生成 .env → 复制 systemd unit
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
DEPLOY="$ROOT/deploy/linux"
echo "============================================"
echo " SPOT Web 部署  root=$ROOT"
echo "============================================"

# ---- 1. Python 版本检查 ----
# 本地开发用 Python 3.12.9；系统自带 python3 太旧时（如 Ubuntu 20.04 的 3.8），
# 可用环境变量指定解释器（最低要求 3.10，推荐与本地一致的 3.12）：
#   sudo PYTHON=/opt/python312/bin/python3.12 bash deploy/linux/install.sh
PY="${PYTHON:-$(command -v python3 || true)}"
if [ -z "$PY" ]; then echo "[ERROR] 找不到 python3，可用 PYTHON=python3.12 指定"; exit 1; fi
if ! command -v "$PY" >/dev/null 2>&1 && [ ! -x "$PY" ]; then
  echo "[ERROR] 找不到解释器: $PY"; exit 1
fi
V="$("$PY" -c 'import sys;print("%d.%d"%sys.version_info[:2])')"
echo "[1/6] Python $V  ($PY)"
if ! "$PY" -c 'import sys;sys.exit(0 if sys.version_info >= (3,10) else 1)'; then
  echo "[ERROR] 需要 Python >= 3.10（本地开发用 3.12.9），当前为 $V" >&2
  echo "        Ubuntu 20.04 可从华为云源码编译 Python 3.12.9:" >&2
  echo "          wget https://mirrors.huaweicloud.com/python/3.12.9/Python-3.12.9.tgz" >&2
  echo "          编译到 /opt/python312 后执行:" >&2
  echo "          sudo PYTHON=/opt/python312/bin/python3.12 bash deploy/linux/install.sh" >&2
  exit 1
fi

# ---- 2. 系统用户 ----
echo "[2/6] 创建 spot 系统用户"
if ! id spot >/dev/null 2>&1; then
  useradd --system --create-home --home-dir /var/lib/spot --shell /usr/sbin/nologin spot
else
  echo "       spot 用户已存在，跳过"
fi

# ---- 3. 虚拟环境 + 依赖 ----
echo "[3/6] 创建虚拟环境并安装依赖（PyPI 走阿里云镜像）"
PIP_INDEX="https://mirrors.aliyun.com/pypi/simple/"
PIP_ARGS=(-i "$PIP_INDEX" --trusted-host mirrors.aliyun.com)
if [ ! -x "$ROOT/.venv/bin/python" ]; then
  "$PY" -m venv "$ROOT/.venv"
fi
# 在 venv 内写死阿里云源，之后手动 pip install 也自动走镜像
cat > "$ROOT/.venv/pip.conf" <<'PIPCONF'
[global]
index-url = https://mirrors.aliyun.com/pypi/simple/
trusted-host = mirrors.aliyun.com
PIPCONF
"$ROOT/.venv/bin/python" -m pip install "${PIP_ARGS[@]}" --upgrade pip
"$ROOT/.venv/bin/python" -m pip install "${PIP_ARGS[@]}" -r "$DEPLOY/requirements-web.txt"
chown -R spot:spot "$ROOT/.venv" 2>/dev/null || true

# ---- 4. 可写目录 + 默认映射配置 ----
echo "[4/6] 准备可写目录"
mkdir -p "$ROOT/output/_uploads" "$ROOT/resources/mappings" /var/lib/spot/auth
# X3.json 是运行时配置（被 git 忽略），首次部署从模板复制，之后不再覆盖
if [ ! -f "$ROOT/resources/mappings/X3.json" ] && [ -f "$ROOT/resources/mappings/X3.default.json" ]; then
  cp "$ROOT/resources/mappings/X3.default.json" "$ROOT/resources/mappings/X3.json"
  echo "       已从模板生成 resources/mappings/X3.json"
fi
chown -R spot:spot "$ROOT/output" "$ROOT/resources"
chown -R spot:spot /var/lib/spot
chmod 755 "$ROOT"

# ---- 5. 环境变量文件 ----
echo "[5/6] 生成 .env"
if [ ! -f "$DEPLOY/.env" ]; then
  cp "$DEPLOY/.env.example" "$DEPLOY/.env"
  sed -i "s|^# PITCH_AUTH_STORE_DIR=.*|PITCH_AUTH_STORE_DIR=/var/lib/spot/auth|" "$DEPLOY/.env"
  echo "       已生成 .env，登录密码为默认的 1234（对外网开放时建议改强密码）"
  echo "       修改位置：$DEPLOY/.env 的 PITCH_AUTH_PASSWORD"
fi
chown spot:spot "$DEPLOY/.env"
chmod 640 "$DEPLOY/.env"

# ---- 6. systemd unit（修正路径） ----
echo "[6/6] 安装 systemd unit"
UNIT="$DEPLOY/spot.service"
TMPUNIT="$(mktemp)"
sed -e "s|/opt/spot|$ROOT|g" "$UNIT" > "$TMPUNIT"
cp "$TMPUNIT" /etc/systemd/system/spot.service
rm -f "$TMPUNIT"
systemctl daemon-reload
chmod +x "$DEPLOY/start.sh"

echo
echo "安装完成。接下来的操作："
echo "  sudo systemctl enable --now spot"
echo "  sudo systemctl status spot"
echo "  curl http://127.0.0.1:8080/api/health"
echo "  配置 nginx：sudo cp '$DEPLOY/nginx-spot.conf' /etc/nginx/conf.d/spot.conf"
echo "              sudo nginx -t && sudo systemctl reload nginx"
