#!/usr/bin/env bash
# 一键拉起阿星内容工作台：content-loop 主入口 + 检查麦田大屏 / 小红书采集表格。
# 顶部「麦田大屏」「小红书采集」两个按钮分别跳麦田大屏和飞书多维表格（见 .env 的 MAITIAN_URL / XHS_FEISHU_URL）。
set -euo pipefail
cd "$(dirname "$0")"

LOOP_PORT="${CONTENT_LOOP_PORT:-8787}"
MAITIAN_PORT="${MAITIAN_PORT:-8788}"

echo "==> 阿星内容工作台"
echo "    内容总控台（主入口）: http://127.0.0.1:${LOOP_PORT}"

if curl -s -o /dev/null -m 2 "http://127.0.0.1:${MAITIAN_PORT}/"; then
  echo "    麦田大屏: 已在跑 (${MAITIAN_PORT})"
else
  echo "    [提醒] 麦田大屏未响应 (${MAITIAN_PORT})。它由麦田守护进程托管："
  echo "           cd ~/Downloads/code/mdldm-maitian && node src/hub.mjs daemon"
fi

if [ -f .env ] && grep -q '^XHS_FEISHU_URL=.*feishu.cn' .env; then
  echo "    小红书采集表格: 已配置（顶部按钮直达）"
else
  echo "    [提醒] 未配置小红书采集表格地址，顶部「小红书采集」按钮不显示。"
fi

exec env CONTENT_LOOP_PORT="${LOOP_PORT}" ./start.sh
