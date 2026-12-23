#!/bin/bash
# 双击安装本项目的隔离运行环境。
cd "$(dirname "$0")" || exit 1
set -e
COACH_PYTHON=""
for candidate in python3.12 python3.11 python3; do
  if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -c 'import sys; sys.exit(0 if sys.version_info >= (3,11) else 1)' 2>/dev/null; then
    COACH_PYTHON="$candidate"
    break
  fi
done
if [ -z "$COACH_PYTHON" ]; then
  bundled="$HOME/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3"
  if [ -x "$bundled" ] && "$bundled" -c 'import sys; sys.exit(0 if sys.version_info >= (3,11) else 1)'; then
    COACH_PYTHON="$bundled"
  fi
fi
if [ -z "$COACH_PYTHON" ]; then
  echo "需要 Python 3.11 或以上，推荐安装 Python 3.12 后重试。"
  read -n 1 -s -r -p "按任意键关闭…"
  exit 1
fi
trap 'echo "安装未完成，请检查上方错误后重试。"; read -n 1 -s -r -p "按任意键关闭…"' ERR
"$COACH_PYTHON" -m venv .venv
./.venv/bin/python -m pip install -r requirements.lock
echo "安装完成。双击 start.command 启动工作台。"
read -n 1 -s -r -p "按任意键关闭…"
