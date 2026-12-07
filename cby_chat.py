#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""cby_chat.py — 使用 CodeBuddy (cby) 免费混元模型每日自动对话打卡

功能：
  1. 检查今日 WorkBuddy 活跃地图是否已完成对话打卡（避免重复对话消耗）。
  2. 若今日未打卡（或指定 --force），调用 cby 的免费混元模型 (hy4-preview) 进行一次简短对话。
  3. 对话完成后校验活跃地图状态，点亮热力墙并记录日志。

用法：
  python3 cby_chat.py run             # 默认运行（若今日已活跃则跳过）
  python3 cby_chat.py run --force     # 强制执行一次对话打卡
  python3 cby_chat.py status          # 查看今日活跃地图与打卡状态
  python3 cby_chat.py silent          # 静默模式（供 crontab / 开机启动调用）
"""

import argparse
from datetime import datetime
import json
import os
import random
import shutil
import subprocess
import sys
import time

# 尝试导入同目录下的 signin 模块以复用登录凭据与日历接口
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

try:
    import signin
except ImportError:
    signin = None

DEFAULT_MODEL = os.environ.get("CBY_MODEL", "deepseek-v4.1-flash")  # 显式固定模型，避免跟随账号默认模型漂移
DEFAULT_LOG_FILE = os.environ.get("CBY_LOG_PATH", os.path.join(SCRIPT_DIR, "cby_chat.log"))
DEFAULT_TIMEOUT = 60

SAMPLE_PROMPTS = [
    "请用一句话分享一句积极向上的每日一言。",
    "早上好，请用简短一句话为新的一天加油打气。",
    "请用一句话介绍一个生活中的实用小技巧。",
    "请用一句话分享一个程序员幽默或冷知识。",
    "今天也是元气满满的一天，请用一句话送上美好的祝愿。",
]


def find_cby():
    """定位 cby / codebuddy 命令行可执行文件。"""
    custom = os.environ.get("CBY_BIN")
    if custom and os.path.isfile(custom) and os.access(custom, os.X_OK):
        return custom

    candidates = [
        shutil.which("cby"),
        os.path.expanduser("~/.local/bin/cby"),
        "/home/ubuntu/.local/bin/cby",
        shutil.which("codebuddy"),
        os.path.expanduser("~/.volta/bin/codebuddy"),
        shutil.which("cbc"),
    ]
    if sys.platform == "win32":
        candidates.extend([
            shutil.which("cby.cmd"),
            shutil.which("codebuddy.cmd"),
            shutil.which("cby.exe"),
        ])

    for path in candidates:
        if path and os.path.isfile(path) and (sys.platform == "win32" or os.access(path, os.X_OK)):
            return path
    return None


def get_heatmap_status():
    """获取 WorkBuddy 今日活跃地图状态。"""
    if not signin:
        return {"available": False, "error": "未找到 signin 模块"}

    try:
        auth_file, looked_in = signin.find_auth_file()
        if not auth_file:
            return {"available": False, "error": "未找到 WorkBuddy 凭据文件"}
        session = signin.resolve_session(signin.load_session(auth_file))
        headers = signin.build_headers(session)
        endpoint = getattr(signin, "DEFAULT_ENDPOINT", "https://copilot.tencent.com")
        code, body = signin.get(endpoint + "/v2/activity/growth/heatmap", headers)
        if code != 200:
            return {"available": False, "error": f"HTTP {code}"}
        today = signin.dig(body, "today") or {}
        return {
            "available": True,
            "date": today.get("date"),
            "is_active": bool(today.get("is_active", False)),
            "score": today.get("score", 0),
            "status_text": today.get("status_text", ""),
        }
    except Exception as e:
        return {"available": False, "error": str(e)}


def wait_heatmap_active(timeout=40, interval=10):
    """热力墙由服务端异步聚合，对话后轮询等待点亮。"""
    deadline = time.time() + timeout
    while True:
        status = get_heatmap_status()
        if not status.get("available") or status.get("is_active") or time.time() >= deadline:
            return status
        time.sleep(interval)


def log_event(data, log_path=DEFAULT_LOG_FILE):
    """向日志文件追加一行记录。"""
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{now}] {json.dumps(data, ensure_ascii=False)}\n"
    try:
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(line)
    except Exception as e:
        sys.stderr.write(f"写入日志失败: {e}\n")


def execute_chat(cby_bin, model, prompt, timeout=DEFAULT_TIMEOUT):
    """调用 cby 执行一次无副作用的对话。"""
    cmd = [cby_bin, "-p"]
    if model:
        cmd += ["--model", model]
    cmd += ["--output-format", "text", prompt]
    # 清理非标准环境变量以保证子进程调用平稳
    env = os.environ.copy()
    proc = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=timeout,
        env=env,
    )
    if proc.returncode != 0:
        err = proc.stderr.strip() or f"退出码 {proc.returncode}"
        raise RuntimeError(f"cby 对话失败: {err}")
    return proc.stdout.strip()


def cmd_status(args):
    """查看今日活跃地图状态与环境检查。"""
    cby_bin = find_cby()
    print("==========================================")
    print("  🤖 WorkBuddy / cby 自动对话打卡状态检查 ")
    print("==========================================")
    print(f"cby 执行程序 : {cby_bin or '未找到 (请检查 cby 是否安装)'}")
    print(f"使用模型     : {args.model}")

    status = get_heatmap_status()
    if status.get("available"):
        active_mark = "✓ 已完成（已点亮）" if status.get("is_active") else "✗ 今日未活跃（待打卡）"
        print(f"今日日期     : {status.get('date')}")
        print(f"打卡状态     : {active_mark}")
        print(f"当前热力积分 : {status.get('score')}")
        print(f"官方状态说明 : {status.get('status_text')}")
    else:
        print(f"活跃地图状态 : 无法获取 ({status.get('error')})")
    print("==========================================")
    return 0


def cmd_run(args, silent=False):
    """执行打卡逻辑。"""
    cby_bin = find_cby()
    if not cby_bin:
        msg = "未找到 cby 可执行文件，无法执行自动对话"
        if not silent:
            sys.stderr.write(f"[ERROR] {msg}\n")
        log_event({"action": "chat", "result": "ERROR", "error": msg})
        return 1

    # 1. 检查今日活跃状态
    status_before = get_heatmap_status()
    if status_before.get("available") and status_before.get("is_active") and not args.force:
        report = f"今日活跃地图已打卡（score: {status_before.get('score')}），无需重复对话"
        if not silent:
            print(f"ℹ️  {report}")
        log_event({
            "action": "check",
            "result": "SKIPPED",
            "reason": "already_active",
            "score": status_before.get("score"),
            "report": report,
        })
        return 0

    # 2. 选取 Prompt 并执行对话
    prompt = args.prompt or random.choice(SAMPLE_PROMPTS)
    if not silent:
        print(f"🚀 正在使用 cby ({args.model}) 执行自动对话打卡 ...")
        print(f"  Prompt: {prompt}")

    try:
        reply = execute_chat(cby_bin, args.model, prompt, timeout=args.timeout)
        if not reply.strip():
            raise RuntimeError("cby 返回空回复（模型不可用或被限权），视为打卡失败")
        if not silent:
            print(f"  AI 回复: {reply}")
    except Exception as e:
        err_msg = str(e)
        if not silent:
            sys.stderr.write(f"[ERROR] {err_msg}\n")
        log_event({
            "action": "chat",
            "result": "ERROR",
            "model": args.model,
            "error": err_msg,
        })
        return 1

    # 3. 校验打卡后活跃地图更新状态；服务端聚合偶发丢失，未点亮时补发一次对话
    status_after = wait_heatmap_active()
    retried = False
    if status_after.get("available") and not status_after.get("is_active"):
        retried = True
        try:
            reply = execute_chat(cby_bin, args.model, prompt, timeout=args.timeout)
        except Exception as e:
            log_event({"action": "chat", "result": "UNCONFIRMED", "model": args.model,
                       "error": f"热力墙未点亮且补发对话失败: {e}"})
            return 1
        status_after = wait_heatmap_active()
    score_after = status_after.get("score") if status_after.get("available") else None
    confirmed = not status_after.get("available") or status_after.get("is_active")
    report = f"成功通过 cby ({args.model}) 完成每日对话打卡，AI 回复：{reply[:50]}"
    if retried:
        report += "；首次对话未点亮热力墙，已补发一次"
    if score_after is not None:
        report += f"；今日热力分: {score_after}"
    if not confirmed:
        report += "；热力墙仍未点亮"

    if not silent:
        print(f"✓ {report}")

    log_event({
        "action": "chat",
        "result": "SUCCESS" if confirmed else "UNCONFIRMED",
        "model": args.model,
        "prompt": prompt,
        "reply": reply,
        "retried": retried,
        "score_after": score_after,
        "report": report,
    })
    return 0 if confirmed else 1


def main():
    parser = argparse.ArgumentParser(description="WorkBuddy / cby 混元模型每日自动对话打卡")
    subparsers = parser.add_subparsers(dest="command")

    # status
    p_status = subparsers.add_parser("status", help="查看今日打卡状态与环境信息")
    p_status.add_argument("--model", default=DEFAULT_MODEL, help=f"模型名称 (默认: {DEFAULT_MODEL})")

    # run
    p_run = subparsers.add_parser("run", help="执行打卡（已打卡则自动跳过）")
    p_run.add_argument("--model", default=DEFAULT_MODEL, help=f"模型名称 (默认: {DEFAULT_MODEL})")
    p_run.add_argument("--prompt", default="", help="自定义发送内容")
    p_run.add_argument("--force", action="store_true", help="即使今日已打卡也强制执行一次对话")
    p_run.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT, help="超时时间(秒)")

    # silent (供 crontab / 开机任务无控制台输出调用)
    p_silent = subparsers.add_parser("silent", help="静默模式")
    p_silent.add_argument("--model", default=DEFAULT_MODEL, help=f"模型名称 (默认: {DEFAULT_MODEL})")
    p_silent.add_argument("--force", action="store_true", help="强制执行")
    p_silent.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT, help="超时时间(秒)")

    args, unknown = parser.parse_known_args()

    # 兼容直接传入 silent 或参数为空
    cmd = args.command
    if not cmd:
        if "silent" in sys.argv:
            cmd = "silent"
        elif "status" in sys.argv:
            cmd = "status"
        else:
            cmd = "run"

    if cmd == "status":
        args.model = getattr(args, "model", DEFAULT_MODEL)
        return cmd_status(args)
    elif cmd == "silent":
        args.model = getattr(args, "model", DEFAULT_MODEL)
        args.force = getattr(args, "force", False)
        args.prompt = ""
        args.timeout = getattr(args, "timeout", DEFAULT_TIMEOUT)
        return cmd_run(args, silent=True)
    else:  # run
        args.model = getattr(args, "model", DEFAULT_MODEL)
        args.prompt = getattr(args, "prompt", "")
        args.force = getattr(args, "force", False)
        args.timeout = getattr(args, "timeout", DEFAULT_TIMEOUT)
        return cmd_run(args, silent=False)


if __name__ == "__main__":
    sys.exit(main())