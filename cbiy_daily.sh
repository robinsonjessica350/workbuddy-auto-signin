#!/usr/bin/env bash
# cbiy 国际版每日活跃：用 deepseek-v4.1-flash 发起一次有效对话
# 依据 CodeBuddy 国际站规则：客户端当天有有效对话即自动获得每日活跃奖励（Free 30 积分/天，次日结算）
export TZ="Asia/Shanghai"
cd "$(dirname "$0")" || exit 1
LOG="cbiy_daily.log"
MODEL="deepseek-v4.1-flash"
PROMPTS=(
  "请用一句话分享一个生活中的实用小技巧。"
  "请用一句话分享一句积极向上的每日一言。"
  "请用一句话介绍一个健康小常识。"
  "请用一句话分享一个程序员幽默。"
)
prompt="${PROMPTS[$((RANDOM % ${#PROMPTS[@]}))]}"
echo "[$(date '+%F %T')] start: $prompt" >> "$LOG"
out="$(/home/ubuntu/.local/bin/cbiy -p --model "$MODEL" --output-format text "$prompt" 2>&1)"
rc=$?
if [ -n "$out" ]; then
  printf '%s\n' "$out" >> "$LOG"
fi
if [ "$rc" -eq 0 ]; then
  if [ -z "$(printf '%s' "$out" | tr -d '[:space:]')" ] || \
     printf '%s\n' "$out" | grep -qE '^(400|401|403|404|429|500|502|503)[[:space:]]|service info not found|Please use --model|Currently supported models'; then
    rc=1
  fi
fi
echo "[$(date '+%F %T')] rc=$rc" >> "$LOG"
exit $rc
