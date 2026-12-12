#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

PORT="${CONTENT_LOOP_PORT:-8787}"
HOST="${CONTENT_LOOP_HOST:-127.0.0.1}"

# 挑一个依赖齐全的 python：本项目需要 Pillow（app/adapters/media.py 用到 PIL）。
# Homebrew 的 python3（3.14）默认没装 Pillow 且受 PEP 668 限制，直接用会启动即崩，
# 所以按顺序探测，选第一个能 import PIL 的解释器。
pick_python() {
  local cands=(
    "${AXING_PYTHON:-}"
    /usr/local/bin/python3
    /opt/homebrew/bin/python3
    /usr/bin/python3
    "$(command -v python3 2>/dev/null || true)"
  )
  for py in "${cands[@]}"; do
    [ -n "$py" ] && [ -x "$py" ] || continue
    if "$py" -c "import PIL" >/dev/null 2>&1; then
      printf '%s' "$py"; return 0
    fi
  done
  return 1
}

if ! PY="$(pick_python)"; then
  echo "❌ 找不到装了 Pillow 的 python3。" >&2
  echo "   任选其一修复：" >&2
  echo "   1) brew install pillow" >&2
  echo "   2) /opt/homebrew/bin/python3 -m pip install --user --break-system-packages pillow" >&2
  echo "   3) 指定解释器：AXING_PYTHON=/path/to/python3 ./start.sh" >&2
  exit 1
fi

echo "==> 启动阿星本地内容总控台"
echo "    工作目录: $(pwd)"
echo "    解释器:   $PY ($("$PY" --version 2>&1))"

exec "$PY" -m app.server --host "${HOST}" --port "${PORT}"
