#!/usr/bin/env bash
# 视频号抓取服务一键脚本：手动启停 + macOS LaunchAgent 开机/登录自启。
# 仅封装 wx_channels_ctl.py；不另起进程管理，停止时只停技能记录的 PID。
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CTL="$SCRIPT_DIR/wx_channels_ctl.py"
LABEL="${WX_CHANNELS_LAUNCHD_LABEL:-com.soia.wx-channels}"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
STATE_DIR="${SOIA_SKILLS_STATE_HOME:-${XDG_STATE_HOME:-$HOME/.local/state}/soia-skills}/soia-pkm-clip-wechat-channels"
INTERVAL="${WX_CHANNELS_LAUNCHD_INTERVAL:-300}"
PY="${WX_CHANNELS_PYTHON:-$(command -v python3 || true)}"

usage() {
  cat <<EOF
用法: $(basename "$0") <命令>

  start                 启动 en0_direct_proxy(2024) 与 wx_video_download(2022/2023)，已在监听则跳过
  stop                  仅停止技能记录的 PID（校验命令行后才发 SIGTERM）
  status                体检三服务与下载队列
  reset-cache           修复微信 4.x 视频号无下载按钮：优雅退出微信 → 删版本标记 → 重启下载器自动清缓存 → 重开微信
  install-launchagent   写入并加载 LaunchAgent：登录自启，之后每 ${INTERVAL}s 幂等补拉一次（崩溃自愈）
  uninstall-launchagent 卸载并删除 LaunchAgent（不停当前运行中的服务，需要请再执行 stop）
  print-plist           只打印将写入的 plist，不落盘、不加载

环境变量: WX_CHANNELS_LAUNCHD_LABEL / WX_CHANNELS_LAUNCHD_INTERVAL / WX_CHANNELS_PYTHON
EOF
}

need_py() {
  [[ -n "$PY" && -x "$PY" ]] || { echo "未找到 python3，可用 WX_CHANNELS_PYTHON 指定" >&2; exit 1; }
}

render_plist() {
  cat <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>$PY</string>
    <string>$CTL</string>
    <string>start</string>
  </array>
  <key>RunAtLoad</key><true/>
  <key>StartInterval</key><integer>$INTERVAL</integer>
  <key>AbandonProcessGroup</key><true/>
  <key>EnvironmentVariables</key>
  <dict>
    <key>PATH</key><string>/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin</string>
  </dict>
  <key>StandardOutPath</key><string>$STATE_DIR/launchagent.out.log</string>
  <key>StandardErrorPath</key><string>$STATE_DIR/launchagent.err.log</string>
</dict>
</plist>
EOF
}

cmd="${1:-}"
case "$cmd" in
  start)  need_py; exec "$PY" "$CTL" start ;;
  stop)   need_py; exec "$PY" "$CTL" stop ;;
  status) need_py; exec "$PY" "$CTL" doctor ;;
  reset-cache) need_py; exec "$PY" "$CTL" reset-wechat-cache --quit-wechat --reopen-wechat ;;
  print-plist) need_py; render_plist ;;
  install-launchagent)
    [[ "$(uname -s)" == "Darwin" ]] || { echo "LaunchAgent 仅支持 macOS" >&2; exit 1; }
    need_py
    mkdir -p "$STATE_DIR" "$(dirname "$PLIST")"
    render_plist > "$PLIST"
    plutil -lint "$PLIST" >/dev/null
    launchctl bootout "gui/$(id -u)" "$PLIST" 2>/dev/null || true
    launchctl bootstrap "gui/$(id -u)" "$PLIST"
    echo "已安装并加载: $PLIST"
    ;;
  uninstall-launchagent)
    launchctl bootout "gui/$(id -u)" "$PLIST" 2>/dev/null || true
    rm -f "$PLIST"
    echo "已卸载: $PLIST"
    ;;
  -h|--help|help|"") usage ;;
  *) usage >&2; exit 2 ;;
esac
