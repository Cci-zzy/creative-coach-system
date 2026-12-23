#!/bin/bash
cd "$(dirname "$0")" || exit 1
if [ ! -x ".venv/bin/python" ]; then
  echo "请先双击 setup.command 安装运行环境。"
  read -n 1 -s -r -p "按任意键关闭…"
  exit 1
fi
echo "正在启动工作台。停止时按 Control+C。"
./.venv/bin/python -m streamlit run app.py --browser.gatherUsageStats=false
