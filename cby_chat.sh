#!/usr/bin/env bash
# cby_chat.sh — 使用 cby 免费的混元模型 (hy3, x0.00 credits) 自动对话一次打卡

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export PATH="/home/ubuntu/.local/bin:$HOME/.local/bin:$PATH"
LOG_FILE="${SCRIPT_DIR}/cby_chat.log"

# 如果 Python 检查脚本存在且未指定 --force，优先调用支持"已打卡则跳过"的 cby_chat.py
if [ -f "${SCRIPT_DIR}/cby_chat.py" ]; then
    action="${1:-run}"
    exec /usr/local/bin/python3 "${SCRIPT_DIR}/cby_chat.py" "$action" "${@:2}"
else
    # 极简模式：直接使用 cby cli 调用免费的 hy3 对话一次
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] 正在使用 cby (hy3) 自动对话打卡 ..." >> "$LOG_FILE"
    cby -p --model hy3 "你好" >> "$LOG_FILE" 2>&1
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] 打卡完成" >> "$LOG_FILE"
fi
