#!/usr/bin/env bash
# 把「阿星内容工作台」和「麦田数据大屏」交给 macOS launchd 托管：
#   开机自动起、崩了自动重启、关掉终端也不停。
#
# 用法：
#   ./install-services.sh            # 安装并启动两个服务
#   ./install-services.sh status     # 看状态
#   ./install-services.sh restart    # 重启两个服务
#   ./install-services.sh uninstall  # 卸载（不再自启，进程停掉）
set -euo pipefail

WB_LABEL="com.axing.workbench"
MT_LABEL="com.maitian.daemon"
AGENTS="$HOME/Library/LaunchAgents"
LOGS="$HOME/Library/Logs"
UID_="$(id -u)"

WB_DIR="$HOME/Downloads/code/axing-content-loop"
MT_DIR="$HOME/Downloads/code/mdldm-maitian"
WB_PORT=8789

# 定位可执行文件：Node 优先 Homebrew（路径稳定），退回登录 shell 里的。
# python 必须能 import PIL（本项目依赖 Pillow），Homebrew 3.14 默认没有，按候选顺序探测。
NODE="$(command -v /opt/homebrew/bin/node || true)"
[ -z "$NODE" ] && NODE="$(/bin/zsh -lc 'command -v node' 2>/dev/null || true)"

PY=""
for cand in "${AXING_PYTHON:-}" /usr/local/bin/python3 /opt/homebrew/bin/python3 /usr/bin/python3 "$(command -v python3 2>/dev/null || true)"; do
  [ -n "$cand" ] && [ -x "$cand" ] || continue
  if "$cand" -c "import PIL" >/dev/null 2>&1; then PY="$cand"; break; fi
done

die() { echo "❌ $*" >&2; exit 1; }
[ -n "$PY" ]   || die "找不到装了 Pillow 的 python3。先跑：brew install pillow"
[ -n "$NODE" ] || die "找不到 node（麦田要求 Node ≥ 22.5）"
[ -d "$WB_DIR" ] || die "找不到工作台目录：$WB_DIR"
[ -d "$MT_DIR" ] || die "找不到麦田目录：$MT_DIR"

mkdir -p "$AGENTS" "$LOGS/axing" "$LOGS/maitian"

write_wb_plist() {
cat > "$AGENTS/$WB_LABEL.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$WB_LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>$PY</string><string>-m</string><string>app.server</string>
    <string>--host</string><string>127.0.0.1</string>
    <string>--port</string><string>$WB_PORT</string>
  </array>
  <key>WorkingDirectory</key><string>$WB_DIR</string>
  <key>EnvironmentVariables</key>
  <dict>
    <key>PATH</key><string>/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin</string>
    <key>PYTHONUNBUFFERED</key><string>1</string>
  </dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>10</integer>
  <key>StandardOutPath</key><string>$LOGS/axing/workbench.log</string>
  <key>StandardErrorPath</key><string>$LOGS/axing/workbench.err.log</string>
</dict>
</plist>
EOF
}

write_mt_plist() {
cat > "$AGENTS/$MT_LABEL.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$MT_LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>$NODE</string><string>src/hub.mjs</string><string>daemon</string>
  </array>
  <key>WorkingDirectory</key><string>$MT_DIR</string>
  <key>EnvironmentVariables</key>
  <dict>
    <key>PATH</key><string>/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin</string>
  </dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>15</integer>
  <key>StandardOutPath</key><string>$LOGS/maitian/daemon.log</string>
  <key>StandardErrorPath</key><string>$LOGS/maitian/daemon.err.log</string>
</dict>
</plist>
EOF
}

bootout_one() { launchctl bootout "gui/$UID_/$1" 2>/dev/null || true; }
bootstrap_one() {
  launchctl bootstrap "gui/$UID_" "$AGENTS/$1.plist" 2>&1 || {
    echo "   ⚠️  bootstrap 失败，改用 load -w"
    launchctl load -w "$AGENTS/$1.plist" 2>&1 || true
  }
}

do_install() {
  echo "==> 清理本会话里手动起的旧进程"
  pkill -f "hub.mjs daemon" 2>/dev/null || true
  pkill -f "app.server --host 127.0.0.1" 2>/dev/null || true
  sleep 1

  echo "==> 写 launchd 配置"
  write_wb_plist; echo "    $AGENTS/$WB_LABEL.plist"
  write_mt_plist; echo "    $AGENTS/$MT_LABEL.plist"

  echo "==> 加载服务"
  bootout_one "$WB_LABEL"; bootout_one "$MT_LABEL"
  bootstrap_one "$WB_LABEL"
  bootstrap_one "$MT_LABEL"

  echo "==> 等待启动"
  sleep 6
  do_status
}

do_status() {
  echo ""
  echo "── 服务状态 ──"
  for L in "$WB_LABEL" "$MT_LABEL"; do
    if launchctl print "gui/$UID_/$L" >/dev/null 2>&1; then
      state="$(launchctl print "gui/$UID_/$L" 2>/dev/null | awk -F'= ' '/^\tstate = /{print $2}' | head -1)"
      pid="$(launchctl print "gui/$UID_/$L" 2>/dev/null | awk -F'= ' '/^\tpid = /{print $2}' | head -1)"
      echo "  $L: 已加载${state:+ · state=$state}${pid:+ · pid=$pid}"
    else
      echo "  $L: 未加载"
    fi
  done

  echo ""
  echo "── 端口 ──"
  for P in "$WB_PORT" 8788; do
    code="$(curl -sS -o /dev/null -w '%{http_code}' --max-time 4 "http://127.0.0.1:$P/" 2>/dev/null || true)"
    [ "$code" = "200" ] && echo "  $P: HTTP 200 ✅" || echo "  $P: 不通（${code:-无响应}）"
  done

  echo ""
  echo "── 地址 ──"
  echo "  工作台:   http://127.0.0.1:$WB_PORT/"
  echo "  麦田大屏: http://127.0.0.1:8788/"
  echo ""
  echo "日志: ~/Library/Logs/axing/  和  ~/Library/Logs/maitian/"
}

do_restart() {
  for L in "$WB_LABEL" "$MT_LABEL"; do
    launchctl kickstart -k "gui/$UID_/$L" 2>/dev/null && echo "  已重启 $L" || echo "  ⚠️ $L 未加载，先跑安装：./install-services.sh"
  done
  sleep 5; do_status
}

do_uninstall() {
  for L in "$WB_LABEL" "$MT_LABEL"; do
    launchctl bootout "gui/$UID_/$L" 2>/dev/null && echo "  已停止 $L" || true
    rm -f "$AGENTS/$L.plist" && echo "  已删除 $AGENTS/$L.plist"
  done
  pkill -f "hub.mjs daemon" 2>/dev/null || true
  pkill -f "app.server --host 127.0.0.1" 2>/dev/null || true
  echo "卸载完成：不再开机自启。"
}

case "${1:-install}" in
  install)   do_install ;;
  status)    do_status ;;
  restart)   do_restart ;;
  uninstall) do_uninstall ;;
  *) echo "用法: $0 [install|status|restart|uninstall]"; exit 1 ;;
esac
