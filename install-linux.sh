#!/usr/bin/env bash
# install-linux.sh — WorkBuddy 自动签到与 cby 混元对话打卡一键安装（Linux / Crontab）
#
# 支持功能：
#   ./install-linux.sh install    - 自动安装定时任务与开机启动到 crontab（默认）
#   ./install-linux.sh status     - 查看当前定时任务状态与最新签到/对话日志
#   ./install-linux.sh uninstall  - 从 crontab 移除所有任务
#   ./install-linux.sh run-now    - 立即手动触发一次完整签到与 cby 对话打卡

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SIGNIN_PY="${SCRIPT_DIR}/signin.py"
CBY_CHAT_PY="${SCRIPT_DIR}/cby_chat.py"
QODER_SIGNIN_PY="${SCRIPT_DIR}/qoder_signin.py"
QODER_CN_LINUX_PY="${SCRIPT_DIR}/qoder_cn_linux.py"
PYTHON_BIN="$(which python3 || which python || true)"
CBY_BIN="$(which cby || echo "/home/ubuntu/.local/bin/cby")"
CBY2_BIN="$(which cby2 || echo "/home/ubuntu/.local/bin/cby2")"
CBY3_BIN="$(which cby3 || echo "/home/ubuntu/.local/bin/cby3")"
QDY_BIN="$(which qdy || echo "/home/ubuntu/.local/bin/qdy")"
QDY2_BIN="$(which qdy2 || echo "/home/ubuntu/.local/bin/qdy2")"
QDY3_BIN="$(which qdy3 || echo "/home/ubuntu/.local/bin/qdy3")"
ACC2_AUTH_FILE="/home/ubuntu/.codebuddy-acc2/.local/share/CodeBuddyExtension/Data/Public/auth/Tencent-Cloud.coding-copilot.info"
ACC3_AUTH_FILE="/home/ubuntu/.codebuddy-acc3/.local/share/CodeBuddyExtension/Data/Public/auth/Tencent-Cloud.coding-copilot.info"
QODER_ACC1_DIR="/home/ubuntu/.qoder-cn"
QODER_ACC2_DIR="/home/ubuntu/.qoder-cn-acc2"
QODER_ACC3_DIR="/home/ubuntu/.qoder-cn-acc3"
QODER_ACC1_AUTH_FILE="${QODER_ACC1_DIR}/.auth/user"
QODER_ACC2_AUTH_FILE="${QODER_ACC2_DIR}/.auth/user"
QODER_ACC3_AUTH_FILE="${QODER_ACC3_DIR}/.auth/user"
QODER_GLOBAL_SECRETS="/home/ubuntu/.ai-cli/secrets.env"
QODER_GLOBAL_IDENTITY="/home/ubuntu/.ai-cli/qoder_global_device.json"

CRON_START_TAG="# >>> workbuddy-auto-signin >>>"
CRON_END_TAG="# <<< workbuddy-auto-signin <<<"

# 颜色输出
GREEN="\033[0;32m"
YELLOW="\033[1;33m"
CYAN="\033[0;36m"
RED="\033[0;31m"
NC="\033[0m"

echo -e "${CYAN}====================================================${NC}"
echo -e "${CYAN}  🤖 WorkBuddy 签到 & cby 对话打卡 Linux 任务管理器 ${NC}"
echo -e "${CYAN}====================================================${NC}"

# 1. 环境自检
if [ -z "$PYTHON_BIN" ]; then
    echo -e "${RED}[ERROR] 未检测到 Python 3，请先安装 python3：sudo apt update && sudo apt install -y python3${NC}"
    exit 1
fi

if [ ! -f "$SIGNIN_PY" ]; then
    echo -e "${RED}[ERROR] 未找到 signin.py 文件：${SIGNIN_PY}${NC}"
    exit 1
fi

if [ ! -f "$CBY_CHAT_PY" ]; then
    echo -e "${RED}[ERROR] 未找到 cby_chat.py 文件：${CBY_CHAT_PY}${NC}"
    exit 1
fi

if [ ! -f "$QODER_CN_LINUX_PY" ]; then
    echo -e "${RED}[ERROR] 未找到 qoder_cn_linux.py 文件：${QODER_CN_LINUX_PY}${NC}"
    exit 1
fi

echo -e "Python 解释器 : ${GREEN}${PYTHON_BIN}${NC} ($( $PYTHON_BIN --version ))"
echo -e "cby 账号1程序  : ${GREEN}${CBY_BIN}${NC} $([ -x "$CBY_BIN" ] && echo -e "(${GREEN}可用 / 已登录${NC})" || echo -e "(${YELLOW}待安装/非可执行${NC})")"
echo -e "cby 账号2程序  : ${GREEN}${CBY2_BIN}${NC} $([ -x "$CBY2_BIN" ] && ([ -f "$ACC2_AUTH_FILE" ] && echo -e "(${GREEN}可用 / 已登录${NC})" || echo -e "(${YELLOW}可用 / 待登录${NC})") || echo -e "(${YELLOW}待安装/非可执行${NC})")"
echo -e "cby 账号3程序  : ${GREEN}${CBY3_BIN}${NC} $([ -x "$CBY3_BIN" ] && ([ -f "$ACC3_AUTH_FILE" ] && echo -e "(${GREEN}可用 / 已登录${NC})" || echo -e "(${YELLOW}可用 / 待登录${NC})") || echo -e "(${YELLOW}待安装/非可执行${NC})")"
echo -e "qdy 账号1程序  : ${GREEN}${QDY_BIN}${NC} $([ -x "$QDY_BIN" ] && ([ -f "$QODER_ACC1_AUTH_FILE" ] && echo -e "(${GREEN}可用 / 已登录${NC})" || echo -e "(${YELLOW}可用 / 待登录${NC})") || echo -e "(${YELLOW}待安装/非可执行${NC})")"
echo -e "qdy 账号2程序  : ${GREEN}${QDY2_BIN}${NC} $([ -x "$QDY2_BIN" ] && ([ -f "$QODER_ACC2_AUTH_FILE" ] && echo -e "(${GREEN}可用 / 已登录${NC})" || echo -e "(${YELLOW}可用 / 待执行 qdy2 login${NC})") || echo -e "(${YELLOW}待安装/非可执行${NC})")"
echo -e "qdy 账号3程序  : ${GREEN}${QDY3_BIN}${NC} $([ -x "$QDY3_BIN" ] && ([ -f "$QODER_ACC3_AUTH_FILE" ] && echo -e "(${GREEN}可用 / 已登录${NC})" || echo -e "(${YELLOW}可用 / 待执行 qdy3 login${NC})") || echo -e "(${YELLOW}待安装/非可执行${NC})")"
echo -e "Qoder 国际版   : ${GREEN}${QODER_SIGNIN_PY}${NC} $([ -f "$QODER_GLOBAL_SECRETS" ] && [ -f "$QODER_GLOBAL_IDENTITY" ] && echo -e "(${GREEN}Token 与设备标识已配置${NC})" || echo -e "(${YELLOW}待配置 secrets.env / 设备标识${NC})")"
echo -e "脚本执行路径   : ${GREEN}${SCRIPT_DIR}${NC}"

# 计算当前系统时区与北京时间 (UTC+8) 的小时偏移换算
SERVER_OFFSET_HOURS=$("$PYTHON_BIN" -c "import time; print(int(-time.timezone // 3600))")
SERVER_TZ_NAME=$(cat /etc/timezone 2>/dev/null || date +%Z)
echo -e "服务器当前时区 : ${YELLOW}${SERVER_TZ_NAME} (UTC$([ $SERVER_OFFSET_HOURS -ge 0 ] && echo "+$SERVER_OFFSET_HOURS" || echo "$SERVER_OFFSET_HOURS"))${NC}"

to_server_hour() {
    local bj_hour=$1
    echo $(( (bj_hour - 8 + SERVER_OFFSET_HOURS + 24) % 24 ))
}

HOUR_00=$(to_server_hour 0)
HOUR_01=$(to_server_hour 1)
HOUR_08=$(to_server_hour 8)
HOUR_09=$(to_server_hour 9)

# WorkBuddy 成长中心轮询（北京时间 05, 13, 17, 21 点，每号严格相隔 30 分钟）：
#   账号1: 05:15, 13:15, 17:15, 21:15 (分 15)
#   账号2: 05:45, 13:45, 17:45, 21:45 (分 45)
#   账号3: 06:15, 14:15, 18:15, 22:15 (分 15，小时+1)
POLL_HOURS=()
for h in 5 13 17 21; do
    POLL_HOURS+=($(to_server_hour $h))
done
SORTED_POLL_HOURS=$(printf "%s\n" "${POLL_HOURS[@]}" | sort -n | paste -sd, -)

POLL_ACC3_HOURS=()
for h in 6 14 18 22; do
    POLL_ACC3_HOURS+=($(to_server_hour $h))
done
SORTED_POLL_ACC3_HOURS=$(printf "%s\n" "${POLL_ACC3_HOURS[@]}" | sort -n | paste -sd, -)

# Qoder CN 3账号错峰签到（每日 10:00 UTC+8 刷新后，每个号严格间隔 30 分钟）：
#   账号1 (qdy ): 10:05, 12:05, 15:05, 19:05, 22:05
#   账号2 (qdy2): 10:35, 12:35, 15:35, 19:35, 22:35
#   账号3 (qdy3): 11:05, 13:05, 16:05, 20:05, 23:05
QODER_ACC12_HOURS=()
for h in 10 12 15 19 22; do
    QODER_ACC12_HOURS+=($(to_server_hour $h))
done
SORTED_QODER_ACC12_HOURS=$(printf "%s\n" "${QODER_ACC12_HOURS[@]}" | sort -n | paste -sd, -)

QODER_ACC3_HOURS=()
for h in 11 13 16 20 23; do
    QODER_ACC3_HOURS+=($(to_server_hour $h))
done
SORTED_QODER_ACC3_HOURS=$(printf "%s\n" "${QODER_ACC3_HOURS[@]}" | sort -n | paste -sd, -)

# Qoder Global (国际版) 每日 100 Credits 自动领取与补跑（北京时间 10:06, 11:06, 15:06, 19:06, 23:06）
QODER_GLOBAL_HOURS=()
for h in 10 11 15 19 23; do
    QODER_GLOBAL_HOURS+=($(to_server_hour $h))
done
SORTED_QODER_GLOBAL_HOURS=$(printf "%s\n" "${QODER_GLOBAL_HOURS[@]}" | sort -n | paste -sd, -)

action="${1:-install}"

case "$action" in
    uninstall)
        echo -e "\n${YELLOW}[1/1] 正在从 crontab 中移除 WorkBuddy 定时任务...${NC}"
        crontab -l 2>/dev/null | sed "/${CRON_START_TAG}/,/${CRON_END_TAG}/d" | crontab -
        echo -e "${GREEN}✓ 已成功清理 crontab 中的所有 WorkBuddy / cby 定时与开机任务！${NC}"
        ;;

    status)
        echo -e "\n${CYAN}--- [Crontab 任务配置] ---${NC}"
        if crontab -l 2>/dev/null | grep -q "${CRON_START_TAG}"; then
            crontab -l | sed -n "/${CRON_START_TAG}/,/${CRON_END_TAG}/p"
        else
            echo -e "${YELLOW}未在 crontab 中找到已安装的任务。${NC}"
        fi

        echo -e "\n${CYAN}--- [最新自动签到日志 - 账号1 (signin.log)] ---${NC}"
        if [ -f "${SCRIPT_DIR}/signin.log" ]; then
            tail -n 3 "${SCRIPT_DIR}/signin.log"
        else
            echo -e "${YELLOW}尚未生成 signin.log 日志文件。${NC}"
        fi

        echo -e "\n${CYAN}--- [最新自动签到日志 - 账号2 (signin_acc2.log)] ---${NC}"
        if [ -f "${SCRIPT_DIR}/signin_acc2.log" ]; then
            tail -n 3 "${SCRIPT_DIR}/signin_acc2.log"
        elif [ ! -f "$ACC2_AUTH_FILE" ]; then
            echo -e "${YELLOW}账号2尚未登录（待执行 cby2 完成登录）。${NC}"
        else
            echo -e "${YELLOW}尚未生成 signin_acc2.log 日志文件。${NC}"
        fi

        echo -e "\n${CYAN}--- [最新自动签到日志 - 账号3 (signin_acc3.log)] ---${NC}"
        if [ -f "${SCRIPT_DIR}/signin_acc3.log" ]; then
            tail -n 3 "${SCRIPT_DIR}/signin_acc3.log"
        elif [ ! -f "$ACC3_AUTH_FILE" ]; then
            echo -e "${YELLOW}账号3尚未登录（待执行 cby3 完成登录）。${NC}"
        else
            echo -e "${YELLOW}尚未生成 signin_acc3.log 日志文件。${NC}"
        fi

        echo -e "\n${CYAN}--- [最新 cby 对话打卡日志 - 账号1 (cby_chat.log)] ---${NC}"
        if [ -f "${SCRIPT_DIR}/cby_chat.log" ]; then
            tail -n 3 "${SCRIPT_DIR}/cby_chat.log"
        else
            echo -e "${YELLOW}尚未生成 cby_chat.log 日志文件。${NC}"
        fi

        echo -e "\n${CYAN}--- [最新 cby 对话打卡日志 - 账号2 (cby_chat_acc2.log)] ---${NC}"
        if [ -f "${SCRIPT_DIR}/cby_chat_acc2.log" ]; then
            tail -n 3 "${SCRIPT_DIR}/cby_chat_acc2.log"
        elif [ ! -f "$ACC2_AUTH_FILE" ]; then
            echo -e "${YELLOW}账号2尚未登录（待执行 cby2 完成登录）。${NC}"
        else
            echo -e "${YELLOW}尚未生成 cby_chat_acc2.log 日志文件。${NC}"
        fi

        echo -e "\n${CYAN}--- [最新 cby 对话打卡日志 - 账号3 (cby_chat_acc3.log)] ---${NC}"
        if [ -f "${SCRIPT_DIR}/cby_chat_acc3.log" ]; then
            tail -n 3 "${SCRIPT_DIR}/cby_chat_acc3.log"
        elif [ ! -f "$ACC3_AUTH_FILE" ]; then
            echo -e "${YELLOW}账号3尚未登录（待执行 cby3 完成登录）。${NC}"
        else
            echo -e "${YELLOW}尚未生成 cby_chat_acc3.log 日志文件。${NC}"
        fi

        echo -e "\n${CYAN}--- [最新 Qoder CN 签到日志 - 账号1 (qoder_cn_signin.log)] ---${NC}"
        if [ -f "${SCRIPT_DIR}/qoder_cn_signin.log" ]; then
            tail -n 3 "${SCRIPT_DIR}/qoder_cn_signin.log"
        elif [ -f "${SCRIPT_DIR}/qoder_signin.log" ]; then
            tail -n 3 "${SCRIPT_DIR}/qoder_signin.log"
        else
            echo -e "${YELLOW}尚未生成 qoder_cn_signin.log 日志文件。${NC}"
        fi

        echo -e "\n${CYAN}--- [最新 Qoder CN 签到日志 - 账号2 (qoder_cn_acc2_signin.log)] ---${NC}"
        if [ -f "${SCRIPT_DIR}/qoder_cn_acc2_signin.log" ]; then
            tail -n 3 "${SCRIPT_DIR}/qoder_cn_acc2_signin.log"
        elif [ ! -f "$QODER_ACC2_AUTH_FILE" ]; then
            echo -e "${YELLOW}Qoder CN 账号2尚未登录（待执行 qdy2 login 完成登录）。${NC}"
        else
            echo -e "${YELLOW}尚未生成 qoder_cn_acc2_signin.log 日志文件。${NC}"
        fi

        echo -e "\n${CYAN}--- [最新 Qoder CN 签到日志 - 账号3 (qoder_cn_acc3_signin.log)] ---${NC}"
        if [ -f "${SCRIPT_DIR}/qoder_cn_acc3_signin.log" ]; then
            tail -n 3 "${SCRIPT_DIR}/qoder_cn_acc3_signin.log"
        elif [ ! -f "$QODER_ACC3_AUTH_FILE" ]; then
            echo -e "${YELLOW}Qoder CN 账号3尚未登录（待执行 qdy3 login 完成登录）。${NC}"
        else
            echo -e "${YELLOW}尚未生成 qoder_cn_acc3_signin.log 日志文件。${NC}"
        fi

        echo -e "\n${CYAN}--- [Qoder CN 3账号与活动状态自检 (status)] ---${NC}"
        cd "${SCRIPT_DIR}"
        echo -n "  - 账号1 (qdy ) : "
        if [ -f "$QODER_ACC1_AUTH_FILE" ]; then
            env -u QODER_TOKEN -u QODERCN_TOKEN QODERCN_CONFIG_DIR="$QODER_ACC1_DIR" QODER_BASE_URL="https://openapi.qoder.com.cn" "$PYTHON_BIN" "$QODER_CN_LINUX_PY" status 2>&1 || true
        else
            echo -e "${YELLOW}尚未登录（待执行 qdy login 完成登录）。${NC}"
        fi
        echo -n "  - 账号2 (qdy2) : "
        if [ -f "$QODER_ACC2_AUTH_FILE" ]; then
            env -u QODER_TOKEN -u QODERCN_TOKEN QODERCN_CONFIG_DIR="$QODER_ACC2_DIR" QODER_BASE_URL="https://openapi.qoder.com.cn" "$PYTHON_BIN" "$QODER_CN_LINUX_PY" status 2>&1 || true
        else
            echo -e "${YELLOW}尚未登录（待执行 qdy2 login 完成登录）。${NC}"
        fi
        echo -n "  - 账号3 (qdy3) : "
        if [ -f "$QODER_ACC3_AUTH_FILE" ]; then
            env -u QODER_TOKEN -u QODERCN_TOKEN QODERCN_CONFIG_DIR="$QODER_ACC3_DIR" QODER_BASE_URL="https://openapi.qoder.com.cn" "$PYTHON_BIN" "$QODER_CN_LINUX_PY" status 2>&1 || true
        else
            echo -e "${YELLOW}尚未登录（待执行 qdy3 login 完成登录）。${NC}"
        fi

        echo -e "\n${CYAN}--- [最新 Qoder Global (国际版) 签到日志与状态] ---${NC}"
        if [ -f "${SCRIPT_DIR}/qoder_global_signin.log" ]; then
            tail -n 3 "${SCRIPT_DIR}/qoder_global_signin.log"
        else
            echo -e "${YELLOW}尚未生成 qoder_global_signin.log 日志文件。${NC}"
        fi
        echo -n "  - 国际版 (Global) : "
        if [ -f "$QODER_GLOBAL_SECRETS" ] && [ -f "$QODER_SIGNIN_PY" ]; then
            bash -c "set -a && . \"$QODER_GLOBAL_SECRETS\" && set +a && [ -n \"\${QODER_GLOBAL_TOKEN:-}\" ] && http_proxy=\"http://127.0.0.1:7890\" https_proxy=\"http://127.0.0.1:7890\" no_proxy=\"localhost,127.0.0.1\" QODER_MACHINE_IDENTITY=\"$QODER_GLOBAL_IDENTITY\" QODER_TOKEN=\"\${QODER_GLOBAL_TOKEN}\" QODER_BASE_URL=\"https://openapi.qoder.sh\" \"$PYTHON_BIN\" \"$QODER_SIGNIN_PY\" status" 2>&1 || true
        else
            echo -e "${YELLOW}尚未配置 Qoder Global Token（${QODER_GLOBAL_SECRETS}）。${NC}"
        fi

        echo -e "\n${CYAN}--- [活跃地图实时状态 (账号1)] ---${NC}"
        "$PYTHON_BIN" "$CBY_CHAT_PY" status || true

        echo -e "\n${CYAN}--- [活跃地图实时状态 (账号2)] ---${NC}"
        if [ -f "$ACC2_AUTH_FILE" ]; then
            CBY_BIN="$CBY2_BIN" WORKBUDDY_AUTH_FILE="$ACC2_AUTH_FILE" CBY_LOG_PATH="${SCRIPT_DIR}/cby_chat_acc2.log" "$PYTHON_BIN" "$CBY_CHAT_PY" status || true
        else
            echo -e "${YELLOW}账号2尚未登录（待执行 cby2 完成登录）。${NC}"
        fi

        echo -e "\n${CYAN}--- [活跃地图实时状态 (账号3)] ---${NC}"
        if [ -f "$ACC3_AUTH_FILE" ]; then
            CBY_BIN="$CBY3_BIN" WORKBUDDY_AUTH_FILE="$ACC3_AUTH_FILE" CBY_LOG_PATH="${SCRIPT_DIR}/cby_chat_acc3.log" "$PYTHON_BIN" "$CBY_CHAT_PY" status || true
        else
            echo -e "${YELLOW}账号3尚未登录（待执行 cby3 完成登录）。${NC}"
        fi
        ;;

    run-now)
        echo -e "\n${YELLOW}[1/10] 正在立即执行 WorkBuddy 账号1 auto 签到 ...${NC}"
        cd "${SCRIPT_DIR}"
        TZ="Asia/Shanghai" "$PYTHON_BIN" "$SIGNIN_PY" auto

        echo -e "\n${YELLOW}[2/10] 正在执行 WorkBuddy 账号2 auto 签到 ...${NC}"
        cd "${SCRIPT_DIR}"
        if [ -f "$ACC2_AUTH_FILE" ]; then
            WORKBUDDY_AUTH_FILE="$ACC2_AUTH_FILE" WORKBUDDY_SIGNIN_LOG="${SCRIPT_DIR}/signin_acc2.log" TZ="Asia/Shanghai" "$PYTHON_BIN" "$SIGNIN_PY" auto || true
        else
            echo -e "${YELLOW}账号2尚未登录，跳过签到（先执行 cby2 登录）。${NC}"
        fi

        echo -e "\n${YELLOW}[3/10] 正在执行 WorkBuddy 账号3 auto 签到 ...${NC}"
        cd "${SCRIPT_DIR}"
        if [ -f "$ACC3_AUTH_FILE" ]; then
            WORKBUDDY_AUTH_FILE="$ACC3_AUTH_FILE" WORKBUDDY_SIGNIN_LOG="${SCRIPT_DIR}/signin_acc3.log" TZ="Asia/Shanghai" "$PYTHON_BIN" "$SIGNIN_PY" auto || true
        else
            echo -e "${YELLOW}账号3尚未登录，跳过签到（先执行 cby3 登录）。${NC}"
        fi

        echo -e "\n${YELLOW}[4/10] 正在执行 cby 账号1 混元对话打卡 ...${NC}"
        cd "${SCRIPT_DIR}"
        PATH="/home/ubuntu/.local/bin:$PATH" TZ="Asia/Shanghai" "$PYTHON_BIN" "$CBY_CHAT_PY" run

        echo -e "\n${YELLOW}[5/10] 正在执行 cby 账号2 混元对话打卡 ...${NC}"
        cd "${SCRIPT_DIR}"
        if [ -f "$ACC2_AUTH_FILE" ]; then
            CBY_BIN="$CBY2_BIN" WORKBUDDY_AUTH_FILE="$ACC2_AUTH_FILE" CBY_LOG_PATH="${SCRIPT_DIR}/cby_chat_acc2.log" PATH="/home/ubuntu/.local/bin:$PATH" TZ="Asia/Shanghai" "$PYTHON_BIN" "$CBY_CHAT_PY" run || true
        else
            echo -e "${YELLOW}账号2尚未登录，跳过对话打卡。${NC}"
        fi

        echo -e "\n${YELLOW}[6/10] 正在执行 cby 账号3 混元对话打卡 ...${NC}"
        cd "${SCRIPT_DIR}"
        if [ -f "$ACC3_AUTH_FILE" ]; then
            CBY_BIN="$CBY3_BIN" WORKBUDDY_AUTH_FILE="$ACC3_AUTH_FILE" CBY_LOG_PATH="${SCRIPT_DIR}/cby_chat_acc3.log" PATH="/home/ubuntu/.local/bin:$PATH" TZ="Asia/Shanghai" "$PYTHON_BIN" "$CBY_CHAT_PY" run || true
        else
            echo -e "${YELLOW}账号3尚未登录，跳过对话打卡。${NC}"
        fi

        echo -e "\n${YELLOW}[7/10] 正在执行 Qoder CN 账号1 (qdy) auto 签到 ...${NC}"
        cd "${SCRIPT_DIR}"
        if [ -f "$QODER_ACC1_AUTH_FILE" ]; then
            env -u QODER_TOKEN -u QODERCN_TOKEN QODERCN_CONFIG_DIR="$QODER_ACC1_DIR" QODER_BASE_URL="https://openapi.qoder.com.cn" QODER_SIGNIN_LOG="${SCRIPT_DIR}/qoder_cn_signin.log" TZ="Asia/Shanghai" "$PYTHON_BIN" "$QODER_CN_LINUX_PY" auto || true
        else
            echo -e "${YELLOW}Qoder CN 账号1尚未登录，跳过签到（先执行 qdy login 登录）。${NC}"
        fi

        echo -e "\n${YELLOW}[8/10] 正在执行 Qoder CN 账号2 (qdy2) auto 签到 ...${NC}"
        cd "${SCRIPT_DIR}"
        if [ -f "$QODER_ACC2_AUTH_FILE" ]; then
            env -u QODER_TOKEN -u QODERCN_TOKEN QODERCN_CONFIG_DIR="$QODER_ACC2_DIR" QODER_BASE_URL="https://openapi.qoder.com.cn" QODER_SIGNIN_LOG="${SCRIPT_DIR}/qoder_cn_acc2_signin.log" TZ="Asia/Shanghai" "$PYTHON_BIN" "$QODER_CN_LINUX_PY" auto || true
        else
            echo -e "${YELLOW}Qoder CN 账号2尚未登录，跳过签到（先执行 qdy2 login 登录）。${NC}"
        fi

        echo -e "\n${YELLOW}[9/10] 正在执行 Qoder CN 账号3 (qdy3) auto 签到 ...${NC}"
        cd "${SCRIPT_DIR}"
        if [ -f "$QODER_ACC3_AUTH_FILE" ]; then
            env -u QODER_TOKEN -u QODERCN_TOKEN QODERCN_CONFIG_DIR="$QODER_ACC3_DIR" QODER_BASE_URL="https://openapi.qoder.com.cn" QODER_SIGNIN_LOG="${SCRIPT_DIR}/qoder_cn_acc3_signin.log" TZ="Asia/Shanghai" "$PYTHON_BIN" "$QODER_CN_LINUX_PY" auto || true
        else
            echo -e "${YELLOW}Qoder CN 账号3尚未登录，跳过签到（先执行 qdy3 login 登录）。${NC}"
        fi

        echo -e "\n${YELLOW}[10/10] 正在执行 Qoder Global (国际版) auto 签到 ...${NC}"
        cd "${SCRIPT_DIR}"
        if [ -f "$QODER_GLOBAL_SECRETS" ] && [ -f "$QODER_SIGNIN_PY" ]; then
            bash -c "set -a && . \"$QODER_GLOBAL_SECRETS\" && set +a && [ -n \"\${QODER_GLOBAL_TOKEN:-}\" ] && http_proxy=\"http://127.0.0.1:7890\" https_proxy=\"http://127.0.0.1:7890\" no_proxy=\"localhost,127.0.0.1\" QODER_MACHINE_IDENTITY=\"$QODER_GLOBAL_IDENTITY\" QODER_SIGNIN_LOG_EMPTY=\"1\" QODER_TOKEN=\"\${QODER_GLOBAL_TOKEN}\" QODER_BASE_URL=\"https://openapi.qoder.sh\" QODER_SIGNIN_LOG=\"${SCRIPT_DIR}/qoder_global_signin.log\" TZ=\"Asia/Shanghai\" \"$PYTHON_BIN\" \"$QODER_SIGNIN_PY\" auto" || true
        else
            echo -e "${YELLOW}Qoder Global 尚未配置 secrets.env，跳过签到。${NC}"
        fi
        ;;

    install)
        echo -e "\n${YELLOW}[1/3] 正在校验本地凭据与服务端通信状态...${NC}"
        cd "${SCRIPT_DIR}"
        DOCTOR_OUT=$(TZ="Asia/Shanghai" "$PYTHON_BIN" "$SIGNIN_PY" doctor 2>&1 || true)
        echo "  - Doctor (账号1): $DOCTOR_OUT"

        STATUS_OUT=$(TZ="Asia/Shanghai" "$PYTHON_BIN" "$SIGNIN_PY" status 2>&1 || true)
        if echo "$STATUS_OUT" | grep -q '"active": true'; then
            echo -e "  - Status (账号1): ${GREEN}验证成功！服务端已正常识别登录账号。${NC}"
        else
            echo -e "  - Status (账号1): ${YELLOW}$STATUS_OUT${NC}"
        fi

        if [ -f "$ACC2_AUTH_FILE" ]; then
            echo -e "  - Status (账号2): ${GREEN}已就绪 (${ACC2_AUTH_FILE})${NC}"
        else
            echo -e "  - Status (账号2): ${YELLOW}尚未登录（待执行 cby2 登录，登录后自动激活）${NC}"
        fi

        if [ -f "$ACC3_AUTH_FILE" ]; then
            echo -e "  - Status (账号3): ${GREEN}已就绪 (${ACC3_AUTH_FILE})${NC}"
        else
            echo -e "  - Status (账号3): ${YELLOW}尚未登录（待执行 cby3 登录，登录后自动激活）${NC}"
        fi

        echo -e "\n${YELLOW}[2/3] 生成定时与开机任务规则（已自动对齐北京时间 UTC+8，每号间隔 >= 30 分钟）...${NC}"
        echo "  - 每日零点签到 ：北京时间 00:05 (账号1) / 00:35 (账号2) / 01:05 (账号3) -> silent"
        echo "  - 每日早间签到 ：北京时间 08:15 (账号1) / 08:50 (账号2) / 09:25 (账号3) -> silent"
        echo "  - 每日混元打卡 ：北京时间 08:18 (账号1) / 08:53 (账号2) / 09:28 (账号3) -> silent"
        echo "  - 成长中心轮询 ：北京时间 05/13/17/21 点 :15 (账号1) / :45 (账号2) | 06/14/18/22 点 :15 (账号3) -> silent-poll"
        echo "  - 开机自启打卡 ：开机 30 秒 (账号1) / 60 秒 (账号2) / 90 秒 (账号3) 自动打卡 (@reboot) -> silent"
        echo "  - Qoder CN 账号1 (qdy ) ：北京时间 10:05/12:05/15:05/19:05/22:05 -> silent"
        echo "  - Qoder CN 账号2 (qdy2) ：北京时间 10:35/12:35/15:35/19:35/22:35 (间隔30分钟) -> silent"
        echo "  - Qoder CN 账号3 (qdy3) ：北京时间 11:05/13:05/16:05/20:05/23:05 (间隔30分钟) -> silent"
        echo "  - Qoder Global (国际版) ：北京时间 10:06/11:06/15:06/19:06/23:06 -> silent"

        # 临时文件清理并写入新配置
        TMP_CRON=$(mktemp)
        crontab -l 2>/dev/null | sed "/${CRON_START_TAG}/,/${CRON_END_TAG}/d" > "$TMP_CRON" || true

        cat >> "$TMP_CRON" <<EOF
${CRON_START_TAG}
# WorkBuddy 每日零点签到 (账号1: 00:05, 账号2: 00:35, 账号3: 01:05，间隔 30 分钟)
5 ${HOUR_00} * * * cd ${SCRIPT_DIR} && TZ="Asia/Shanghai" ${PYTHON_BIN} ${SIGNIN_PY} silent >> ${SCRIPT_DIR}/cron.log 2>&1
35 ${HOUR_00} * * * cd ${SCRIPT_DIR} && [ -f "${ACC2_AUTH_FILE}" ] && WORKBUDDY_AUTH_FILE="${ACC2_AUTH_FILE}" WORKBUDDY_SIGNIN_LOG="${SCRIPT_DIR}/signin_acc2.log" TZ="Asia/Shanghai" ${PYTHON_BIN} ${SIGNIN_PY} silent >> ${SCRIPT_DIR}/cron_acc2.log 2>&1
5 ${HOUR_01} * * * cd ${SCRIPT_DIR} && [ -f "${ACC3_AUTH_FILE}" ] && WORKBUDDY_AUTH_FILE="${ACC3_AUTH_FILE}" WORKBUDDY_SIGNIN_LOG="${SCRIPT_DIR}/signin_acc3.log" TZ="Asia/Shanghai" ${PYTHON_BIN} ${SIGNIN_PY} silent >> ${SCRIPT_DIR}/cron_acc3.log 2>&1
# WorkBuddy 每日早间签到 (账号1: 08:15, 账号2: 08:50, 账号3: 09:25，间隔 35 分钟)
15 ${HOUR_08} * * * cd ${SCRIPT_DIR} && TZ="Asia/Shanghai" ${PYTHON_BIN} ${SIGNIN_PY} silent >> ${SCRIPT_DIR}/cron.log 2>&1
50 ${HOUR_08} * * * cd ${SCRIPT_DIR} && [ -f "${ACC2_AUTH_FILE}" ] && WORKBUDDY_AUTH_FILE="${ACC2_AUTH_FILE}" WORKBUDDY_SIGNIN_LOG="${SCRIPT_DIR}/signin_acc2.log" TZ="Asia/Shanghai" ${PYTHON_BIN} ${SIGNIN_PY} silent >> ${SCRIPT_DIR}/cron_acc2.log 2>&1
25 ${HOUR_09} * * * cd ${SCRIPT_DIR} && [ -f "${ACC3_AUTH_FILE}" ] && WORKBUDDY_AUTH_FILE="${ACC3_AUTH_FILE}" WORKBUDDY_SIGNIN_LOG="${SCRIPT_DIR}/signin_acc3.log" TZ="Asia/Shanghai" ${PYTHON_BIN} ${SIGNIN_PY} silent >> ${SCRIPT_DIR}/cron_acc3.log 2>&1
# WorkBuddy 成长中心轮询与补签 (账号1: 05/13/17/21 点 :15, 账号2: 05/13/17/21 点 :45, 账号3: 06/14/18/22 点 :15，间隔 30 分钟)
15 ${SORTED_POLL_HOURS} * * * cd ${SCRIPT_DIR} && TZ="Asia/Shanghai" ${PYTHON_BIN} ${SIGNIN_PY} silent-poll >> ${SCRIPT_DIR}/cron.log 2>&1
45 ${SORTED_POLL_HOURS} * * * cd ${SCRIPT_DIR} && [ -f "${ACC2_AUTH_FILE}" ] && WORKBUDDY_AUTH_FILE="${ACC2_AUTH_FILE}" WORKBUDDY_SIGNIN_LOG="${SCRIPT_DIR}/signin_acc2.log" TZ="Asia/Shanghai" ${PYTHON_BIN} ${SIGNIN_PY} silent-poll >> ${SCRIPT_DIR}/cron_acc2.log 2>&1
15 ${SORTED_POLL_ACC3_HOURS} * * * cd ${SCRIPT_DIR} && [ -f "${ACC3_AUTH_FILE}" ] && WORKBUDDY_AUTH_FILE="${ACC3_AUTH_FILE}" WORKBUDDY_SIGNIN_LOG="${SCRIPT_DIR}/signin_acc3.log" TZ="Asia/Shanghai" ${PYTHON_BIN} ${SIGNIN_PY} silent-poll >> ${SCRIPT_DIR}/cron_acc3.log 2>&1
# WorkBuddy / cby 混元模型开机自启动打卡 (账号1: 30秒, 账号2: 60秒, 账号3: 90秒)
@reboot sleep 30 && cd ${SCRIPT_DIR} && PATH="/home/ubuntu/.local/bin:\$PATH" TZ="Asia/Shanghai" ${PYTHON_BIN} ${CBY_CHAT_PY} silent >> ${SCRIPT_DIR}/cby_chat.log 2>&1
@reboot sleep 60 && cd ${SCRIPT_DIR} && [ -f "${ACC2_AUTH_FILE}" ] && CBY_BIN="${CBY2_BIN}" WORKBUDDY_AUTH_FILE="${ACC2_AUTH_FILE}" CBY_LOG_PATH="${SCRIPT_DIR}/cby_chat_acc2.log" PATH="/home/ubuntu/.local/bin:\$PATH" TZ="Asia/Shanghai" ${PYTHON_BIN} ${CBY_CHAT_PY} silent >> ${SCRIPT_DIR}/cby_chat_acc2.log 2>&1
@reboot sleep 90 && cd ${SCRIPT_DIR} && [ -f "${ACC3_AUTH_FILE}" ] && CBY_BIN="${CBY3_BIN}" WORKBUDDY_AUTH_FILE="${ACC3_AUTH_FILE}" CBY_LOG_PATH="${SCRIPT_DIR}/cby_chat_acc3.log" PATH="/home/ubuntu/.local/bin:\$PATH" TZ="Asia/Shanghai" ${PYTHON_BIN} ${CBY_CHAT_PY} silent >> ${SCRIPT_DIR}/cby_chat_acc3.log 2>&1
# WorkBuddy / cby 混元模型每日自动对话打卡 (账号1: 08:18, 账号2: 08:53, 账号3: 09:28，间隔 35 分钟)
18 ${HOUR_08} * * * cd ${SCRIPT_DIR} && PATH="/home/ubuntu/.local/bin:\$PATH" TZ="Asia/Shanghai" ${PYTHON_BIN} ${CBY_CHAT_PY} silent >> ${SCRIPT_DIR}/cby_chat.log 2>&1
53 ${HOUR_08} * * * cd ${SCRIPT_DIR} && [ -f "${ACC2_AUTH_FILE}" ] && CBY_BIN="${CBY2_BIN}" WORKBUDDY_AUTH_FILE="${ACC2_AUTH_FILE}" CBY_LOG_PATH="${SCRIPT_DIR}/cby_chat_acc2.log" PATH="/home/ubuntu/.local/bin:\$PATH" TZ="Asia/Shanghai" ${PYTHON_BIN} ${CBY_CHAT_PY} silent >> ${SCRIPT_DIR}/cby_chat_acc2.log 2>&1
28 ${HOUR_09} * * * cd ${SCRIPT_DIR} && [ -f "${ACC3_AUTH_FILE}" ] && CBY_BIN="${CBY3_BIN}" WORKBUDDY_AUTH_FILE="${ACC3_AUTH_FILE}" CBY_LOG_PATH="${SCRIPT_DIR}/cby_chat_acc3.log" PATH="/home/ubuntu/.local/bin:\$PATH" TZ="Asia/Shanghai" ${PYTHON_BIN} ${CBY_CHAT_PY} silent >> ${SCRIPT_DIR}/cby_chat_acc3.log 2>&1
# Qoder CN 账号1 (qdy) 每日 100 Credits 自动领取与补跑 (北京时间 10:05, 12:05, 15:05, 19:05, 22:05)
5 ${SORTED_QODER_ACC12_HOURS} * * * cd ${SCRIPT_DIR} && [ -f "${QODER_ACC1_AUTH_FILE}" ] && env -u QODER_TOKEN -u QODERCN_TOKEN QODERCN_CONFIG_DIR="${QODER_ACC1_DIR}" QODER_BASE_URL="https://openapi.qoder.com.cn" QODER_SIGNIN_LOG="${SCRIPT_DIR}/qoder_cn_signin.log" TZ="Asia/Shanghai" ${PYTHON_BIN} ${QODER_CN_LINUX_PY} silent >> ${SCRIPT_DIR}/qoder_cn_cron.log 2>&1
# Qoder CN 账号2 (qdy2) 每日 100 Credits 自动领取与补跑 (北京时间 10:35, 12:35, 15:35, 19:35, 22:35，间隔 30 分钟)
35 ${SORTED_QODER_ACC12_HOURS} * * * cd ${SCRIPT_DIR} && [ -f "${QODER_ACC2_AUTH_FILE}" ] && env -u QODER_TOKEN -u QODERCN_TOKEN QODERCN_CONFIG_DIR="${QODER_ACC2_DIR}" QODER_BASE_URL="https://openapi.qoder.com.cn" QODER_SIGNIN_LOG="${SCRIPT_DIR}/qoder_cn_acc2_signin.log" TZ="Asia/Shanghai" ${PYTHON_BIN} ${QODER_CN_LINUX_PY} silent >> ${SCRIPT_DIR}/qoder_cn_acc2_cron.log 2>&1
# Qoder CN 账号3 (qdy3) 每日 100 Credits 自动领取与补跑 (北京时间 11:05, 13:05, 16:05, 20:05, 23:05，间隔 30 分钟)
5 ${SORTED_QODER_ACC3_HOURS} * * * cd ${SCRIPT_DIR} && [ -f "${QODER_ACC3_AUTH_FILE}" ] && env -u QODER_TOKEN -u QODERCN_TOKEN QODERCN_CONFIG_DIR="${QODER_ACC3_DIR}" QODER_BASE_URL="https://openapi.qoder.com.cn" QODER_SIGNIN_LOG="${SCRIPT_DIR}/qoder_cn_acc3_signin.log" TZ="Asia/Shanghai" ${PYTHON_BIN} ${QODER_CN_LINUX_PY} silent >> ${SCRIPT_DIR}/qoder_cn_acc3_cron.log 2>&1
# Qoder Global (国际版) 每日 100 Credits 自动领取与补跑 (北京时间 10:06, 11:06, 15:06, 19:06, 23:06)
6 ${SORTED_QODER_GLOBAL_HOURS} * * * cd ${SCRIPT_DIR} && [ -f "${QODER_GLOBAL_SECRETS}" ] && . "${QODER_GLOBAL_SECRETS}" && [ -n "\${QODER_GLOBAL_TOKEN:-}" ] && http_proxy="http://127.0.0.1:7890" https_proxy="http://127.0.0.1:7890" no_proxy="localhost,127.0.0.1" QODER_MACHINE_IDENTITY="${QODER_GLOBAL_IDENTITY}" QODER_SIGNIN_LOG_EMPTY="1" QODER_TOKEN="\${QODER_GLOBAL_TOKEN}" QODER_BASE_URL="https://openapi.qoder.sh" QODER_SIGNIN_LOG="${SCRIPT_DIR}/qoder_global_signin.log" TZ="Asia/Shanghai" ${PYTHON_BIN} ${QODER_SIGNIN_PY} silent >> ${SCRIPT_DIR}/qoder_global_cron.log 2>&1
${CRON_END_TAG}
EOF

        echo -e "\n${YELLOW}[3/3] 正在写入 crontab ...${NC}"
        crontab "$TMP_CRON"
        rm -f "$TMP_CRON"

        echo -e "${GREEN}✓ 7账号全量自动任务安装成功（WorkBuddy/cby ×3 + Qoder CN ×3 + Qoder Global ×1）！${NC}"
        echo -e "\n${CYAN}已生效的 Crontab 规则如下：${NC}"
        crontab -l | sed -n "/${CRON_START_TAG}/,/${CRON_END_TAG}/p"
        echo -e "\n提示：WorkBuddy 签到日志写入 ${CYAN}${SCRIPT_DIR}/signin.log${NC} / ${CYAN}${SCRIPT_DIR}/signin_acc2.log${NC} / ${CYAN}${SCRIPT_DIR}/signin_acc3.log${NC}"
        echo -e "      cby 对话打卡日志写入 ${CYAN}${SCRIPT_DIR}/cby_chat.log${NC} / ${CYAN}${SCRIPT_DIR}/cby_chat_acc2.log${NC} / ${CYAN}${SCRIPT_DIR}/cby_chat_acc3.log${NC}"
        echo -e "      Qoder CN 三账号日志写入 ${CYAN}${SCRIPT_DIR}/qoder_cn_signin.log${NC} / ${CYAN}${SCRIPT_DIR}/qoder_cn_acc2_signin.log${NC} / ${CYAN}${SCRIPT_DIR}/qoder_cn_acc3_signin.log${NC}"
        echo -e "      Qoder Global 日志写入 ${CYAN}${SCRIPT_DIR}/qoder_global_signin.log${NC}"
        ;;

    *)
        echo -e "${RED}未知操作: $action${NC}"
        echo "用法: $0 [install|status|uninstall|run-now]"
        exit 1
        ;;
esac
