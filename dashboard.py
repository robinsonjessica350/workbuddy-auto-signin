#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""签到总览面板：聚合 WorkBuddy / cby / Qoder CN / Qoder 国际版的签到与积分状态。

用法：
  python3 dashboard.py serve --host 0.0.0.0 --port 8787
  python3 dashboard.py selftest        # 采集一次并打印 JSON
"""

import argparse
import json
import os
import re
import subprocess
import sys
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.request import Request as _Req, urlopen as _urlopen

SCRIPT_DIR = Path(__file__).resolve().parent
TZ_CN = timezone(timedelta(hours=8))
SECRETS = Path.home() / ".ai-cli" / "secrets.env"
ACC2_AUTH = "/home/ubuntu/.codebuddy-acc2/.local/share/CodeBuddyExtension/Data/Public/auth/Tencent-Cloud.coding-copilot.info"
GLOBAL_IDENTITY = "/home/ubuntu/.ai-cli/qoder_global_device.json"
PROXY = "http://127.0.0.1:7890"

# 远端主机：把其它服务器的 dashboard /api/status 聚合进本页面（各自独立运行，失败显示离线）。
REMOTE_HOSTS = [
    {"name": "242", "url": "http://192.168.2.242:8787/api/status"},
    {"name": "193", "url": "http://192.168.2.193:8787/api/status"},
]

ACCOUNTS = [
    {"key": "wb1", "kind": "workbuddy", "group": "WorkBuddy 签到", "name": "账号 1",
     "auth": None, "log": "signin.log"},
    {"key": "wb2", "kind": "workbuddy", "group": "WorkBuddy 签到", "name": "账号 2",
     "auth": ACC2_AUTH, "log": "signin_acc2.log"},
    {"key": "cby1", "kind": "cby", "group": "cby 对话打卡", "name": "账号 1",
     "bin": "/home/ubuntu/.local/bin/cby", "auth": None, "log": "cby_chat.log"},
    {"key": "cby2", "kind": "cby", "group": "cby 对话打卡", "name": "账号 2",
     "bin": "/home/ubuntu/.local/bin/cby2", "auth": ACC2_AUTH, "log": "cby_chat_acc2.log"},
    {"key": "cn1", "kind": "qoder_cn", "group": "Qoder CN", "name": "qdy",
     "cfg": "/home/ubuntu/.qoder-cn", "log": "qoder_cn_signin.log"},
    {"key": "cbiy", "kind": "cbiy", "group": "cbiy 国际版活跃", "name": "国际版（deepseek-v4.1-flash）",
     "log": "cbiy_daily.log"},
]

class AuthError(Exception):
    pass


RESULT_TEXT = {
    "CLAIMED": "已领取", "ALREADY": "已领取", "INACTIVE": "无活动",
    "SKIPPED": "已跳过", "DONE": "已完成", "OK": "正常",
    "BLOCKED": "风控拦截", "RISK_BLOCKED": "风控拦截",
    "AUTH_REJECTED": "登录失效", "AUTH_ERROR": "登录异常", "NO_AUTH": "未登录",
    "NETWORK": "网络错误", "TIMEOUT": "超时", "ERROR": "失败",
}


def load_secrets(path=SECRETS):
    data = {}
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return data
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        data[key.strip()] = value.strip().strip('"').strip("'")
    return data


def mask_account(value):
    if not value:
        return ""
    value = str(value)
    if "@" in value:
        name, domain = value.split("@", 1)
        return "%s***@%s" % (name[:3], domain)
    return value


def fmt_local(value):
    if not value:
        return ""
    text = str(value)
    try:
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        dt = datetime.fromisoformat(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(TZ_CN).strftime("%m-%d %H:%M")
    except ValueError:
        return str(value)[:16]


def parse_log(name):
    try:
        with (SCRIPT_DIR / name).open("r", encoding="utf-8", errors="replace") as fh:
            lines = fh.readlines()[-200:]
    except OSError:
        return None
    for line in reversed(lines):
        match = re.match(r"\[([^\]]+)\]\s*(\{.*\})\s*$", line.strip())
        if not match:
            continue
        try:
            payload = json.loads(match.group(2))
        except ValueError:
            continue
        result = payload.get("result") or payload.get("action") or ""
        return {
            "time": match.group(1),
            "result": result,
            "result_text": RESULT_TEXT.get(result, result),
            "report": (payload.get("report") or payload.get("reason") or "")[:180],
        }
    return None


def run(cmd, env_extra=None, timeout=45, allow_fail=False):
    env = os.environ.copy()
    env.setdefault("PATH", "/usr/local/bin:/usr/bin:/bin")
    if env_extra:
        env.update(env_extra)
    proc = subprocess.run(cmd, cwd=str(SCRIPT_DIR), env=env, capture_output=True,
                          text=True, timeout=timeout)
    if proc.returncode != 0 and not allow_fail:
        raise RuntimeError((proc.stderr or proc.stdout or "exit %s" % proc.returncode).strip()[-400:])
    return proc.stdout


def last_json(text):
    for line in reversed(text.strip().splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                return json.loads(line)
            except ValueError:
                continue
    raise RuntimeError("无法解析输出: %s" % text[-200:])


WB_ACCT_CODE = r'''
import json, os, sys
sys.path.insert(0, os.getcwd())
import signin
try:
    auth_file, _ = signin.find_auth_file()
    sess = signin.resolve_session(signin.load_session(auth_file))
    acct = sess.get("account") or {}
    print(json.dumps({"nickname": str(acct.get("nickname") or "")}, ensure_ascii=False))
except Exception as exc:
    print(json.dumps({"nickname": "", "error": str(exc)[:120]}, ensure_ascii=False))
'''


def account_of(task):
    """WorkBuddy / cby 的账号昵称（来自 CodeBuddy 登录态 session）。"""
    env = {}
    if task.get("auth"):
        env["WORKBUDDY_AUTH_FILE"] = task["auth"]
    try:
        out = last_json(run([sys.executable, "-c", WB_ACCT_CODE], env, timeout=30, allow_fail=True))
        return out.get("nickname") or ""
    except Exception:
        return ""


def collect_workbuddy(task):
    env = {}
    if task.get("auth"):
        env["WORKBUDDY_AUTH_FILE"] = task["auth"]
    out = last_json(run([sys.executable, "signin.py", "status"], env, allow_fail=True))
    body = out.get("body") or {}
    result = out.get("result") or ""
    if result in ("NO_AUTH", "AUTH_REJECTED", "AUTH_ERROR"):
        raise AuthError(out.get("report") or result)
    if out.get("http") in (401, 403):
        raise AuthError(body.get("msg") or "HTTP %s" % out.get("http"))
    if out.get("http") != 200 or body.get("code") != 0:
        raise RuntimeError(body.get("msg") or "HTTP %s" % out.get("http"))
    data = body.get("data") or {}
    checked = bool(data.get("today_checked_in"))
    return {
        "state": "ok" if checked else "pending",
        "badge": "今日已签到" if checked else "今日未签到",
        "metrics": [
            ["今日", "+%s" % (data.get("today_credit") or 0)],
            ["累计", data.get("total_credits") or 0],
            ["连续", "%s 天" % (data.get("streak_days") or 0)],
        ],
        "note": "本周已签 %s 天 · 连续 %s 天" % (data.get("week_checkin_days") or 0,
                                              data.get("streak_days") or 0),
        "account": account_of(task),
    }


def collect_cby(task):
    env = {"PATH": "/home/ubuntu/.local/bin:" + os.environ.get("PATH", "/usr/bin:/bin")}
    if task.get("bin"):
        env["CBY_BIN"] = task["bin"]
    if task.get("auth"):
        env["WORKBUDDY_AUTH_FILE"] = task["auth"]
    code = "import json,cby_chat;print(json.dumps(cby_chat.get_heatmap_status(),ensure_ascii=False))"
    out = last_json(run([sys.executable, "-c", code], env))
    if not out.get("available"):
        message = out.get("error") or "活跃地图不可用"
        if any(w in message for w in ("凭据", "登录", "auth", "token")):
            raise AuthError(message)
        raise RuntimeError(message)
    active = bool(out.get("is_active"))
    return {
        "state": "ok" if active else "pending",
        "badge": "今日已打卡" if active else "今日未打卡",
        "metrics": [["热力积分", out.get("score", "-")], ["日期", out.get("date", "")]],
        "note": out.get("status_text") or "",
        "account": account_of(task),
    }


CN_CODE = r'''
import json, os, sys
sys.path.insert(0, os.getcwd())
import qoder_cn_linux as m, qoder_signin as q
try:
    sess = m.load_cli_session(config_dir=os.environ["QD_CFG"])
except Exception as exc:
    print(json.dumps({"ok": False, "auth": True, "error": str(exc)[:300]}, ensure_ascii=False))
    raise SystemExit(0)
if q._token_expired(sess):
    print(json.dumps({"ok": False, "auth": True,
                      "error": "登录态已过期（%s）" % sess.get("expiresAt")},
                     ensure_ascii=False))
    raise SystemExit(0)
api = q.Api(sess["token"], "https://openapi.qoder.com.cn", {})
out = {"ok": True, "expires": sess.get("expiresAt"),
       "account": sess.get("account") or sess.get("email") or ""}
code, camp, _ = api.campaigns()
out["campaigns"] = camp if isinstance(camp, dict) else {}
out["campaign_http"] = code
if code in (401, 403):
    out["ok"] = False
    out["auth"] = True
    out["error"] = "登录态被拒绝（HTTP %s）" % code
elif code != 200:
    out["ok"] = False
    out["error"] = "campaigns HTTP %s" % code
ucode, usage, _ = api._raw("/sash/api/v2/me/usage", "GET")
out["usage"] = usage if isinstance(usage, dict) else {}
out["usage_http"] = ucode
pcode, plan, _ = api._raw("/api/v2/user/plan", "GET")
out["plan"] = plan if isinstance(plan, dict) else {}
icode, uinfo, _ = api._raw("/api/v1/userinfo", "GET")
if icode == 200 and isinstance(uinfo, dict) and uinfo.get("name"):
    out["account"] = uinfo["name"]
print(json.dumps(out, ensure_ascii=False))
'''

GLOBAL_CODE = r'''
import json, os, sys
sys.path.insert(0, os.getcwd())
import qoder_signin as q
token = os.environ.get("QODER_GLOBAL_TOKEN") or ""
if not token:
    print(json.dumps({"ok": False, "auth": True, "error": "缺少 QODER_GLOBAL_TOKEN"}, ensure_ascii=False))
    raise SystemExit(0)
api = q.Api(token, "https://openapi.qoder.sh", q.risk_headers(None))
code, camp, _ = api.campaigns()
ucode, usage, _ = api._raw("/sash/api/v2/me/usage", "GET")
pcode, plan, _ = api._raw("/api/v2/user/plan", "GET")
iname = ""
icode, uinfo, _ = api._raw("/api/v1/userinfo", "GET")
if icode == 200 and isinstance(uinfo, dict):
    d = uinfo.get("data") if isinstance(uinfo.get("data"), dict) else uinfo
    iname = str(d.get("name") or d.get("nickname") or d.get("email") or "")
print(json.dumps({"ok": code == 200, "auth": code in (401, 403),
                  "campaigns": camp if isinstance(camp, dict) else {},
                  "campaign_http": code, "usage": usage if isinstance(usage, dict) else {},
                  "usage_http": ucode, "plan": plan if isinstance(plan, dict) else {},
                  "account": iname,
                  "error": None if code == 200 else "HTTP %s" % code},
                 ensure_ascii=False))
'''


def qoder_summary(out, task):
    campaigns = (out.get("campaigns") or {}).get("campaigns") or []
    benefit = next((c for c in campaigns if c.get("actionType") == "CLAIM_BENEFIT"), None)
    usage = (out.get("usage") or {}).get("qoderUsage") or {}
    quota = usage.get("userQuota") or {}
    addon = usage.get("addOnQuota") or {}
    plan = (out.get("plan") or {}).get("plan_tier_name") or usage.get("userType") or ""

    last = task.get("last") or {}
    last_time = str(last.get("time") or "")
    today_str = datetime.now(TZ_CN).strftime("%Y-%m-%d")
    is_today_blocked = last_time.startswith(today_str) and (
        last.get("result") in ("BLOCKED", "RISK_BLOCKED") or "BLOCKED" in str(last.get("report") or "")
    )

    if not benefit:
        if is_today_blocked:
            state, badge = "warn", "风控拦截"
        else:
            state, badge = "warn", "无领取活动"
    elif benefit.get("claimStatus") == "CLAIMED":
        state, badge = "ok", "今日已领取"
    elif benefit.get("claimStatus") == "CLAIMABLE":
        if is_today_blocked:
            state, badge = "warn", "风控拦截"
        else:
            state, badge = "pending", "待领取"
    else:
        state, badge = "warn", benefit.get("claimStatus") or "未知"

    metrics = [
        ["资源包", addon.get("remaining", "-")],
        ["套餐额度", quota.get("remaining", "-")],
        ["今日", "+100" if state == "ok" else "—"],
    ]
    if plan:
        metrics.insert(0, ["方案", str(plan).replace("personal_", "").replace("_", " ")])
    note = "Token 有效期至 %s" % fmt_local(out.get("expires")) if out.get("expires") else ""
    if task["kind"] == "qoder_global":
        note = "设备标识%s" % ("已配置" if Path(GLOBAL_IDENTITY).is_file() else "缺失")
    return {"state": state, "badge": badge, "metrics": metrics, "note": note,
            "expires": fmt_local(out.get("expires"))}


def collect_qoder_cn(task):
    out = last_json(run([sys.executable, "-c", CN_CODE], {"QD_CFG": task["cfg"]}))
    if not out.get("ok"):
        if out.get("auth"):
            raise AuthError(out.get("error") or "登录失效")
        raise RuntimeError(out.get("error") or "查询失败")
    summary = qoder_summary(out, task)
    summary["account"] = mask_account(out.get("account"))
    return summary


def collect_qoder_global(task):
    env = {"http_proxy": PROXY, "https_proxy": PROXY, "no_proxy": "localhost,127.0.0.1",
           "QODER_MACHINE_IDENTITY": GLOBAL_IDENTITY}
    env.update({k: v for k, v in load_secrets().items() if k.startswith("QODER")})
    out = last_json(run([sys.executable, "-c", GLOBAL_CODE], env))
    if not out.get("ok"):
        if out.get("auth"):
            raise AuthError(out.get("error") or "登录失效")
        raise RuntimeError(out.get("error") or "查询失败")
    summary = qoder_summary(out, task)
    summary["account"] = mask_account(out.get("account"))
    return summary


def collect_cbiy(task):
    """cbiy 每日活跃：解析 cbiy_daily.log（[ts] start / 回复 / [ts] rc=N）。"""
    path = Path(task["log"]) if os.path.isabs(str(task["log"])) else SCRIPT_DIR / task["log"]
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()[-200:]
    except OSError:
        raise RuntimeError("日志不存在：%s" % path)
    last_time = None
    rc = None
    body_lines = []
    for i in range(len(lines) - 1, -1, -1):
        m = re.match(r"\[([^\]]+)\]\s*rc=(\d+)\s*$", lines[i])
        if m:
            last_time, rc = m.group(1), m.group(2)
            for j in range(i - 1, max(-1, i - 80), -1):
                s = lines[j].strip()
                if re.match(r"\[[^\]]+\]\s*start:", s):
                    break
                if s and not s.startswith("["):
                    body_lines.append(s)
            body_lines.reverse()
            break
    body_text = "\n".join(body_lines)
    err_hit = (
        not body_lines
        or "Please use --model" in body_text
        or "service info not found" in body_text
        or "Currently supported models" in body_text
        or any(re.match(r"^(400|401|403|404|429|500|502|503)\s", ln) for ln in body_lines)
    )
    ok = (rc == "0") and not err_hit
    if err_hit and body_lines:
        reply = next(
            (ln for ln in body_lines if re.match(r"^(400|401|403|404|429|500|502|503)\s", ln) or "error" in ln.lower()),
            body_lines[0],
        )
    else:
        reply = body_lines[-1] if body_lines else ""
    today = datetime.now(TZ_CN).strftime("%Y-%m-%d")
    is_today = bool(last_time and last_time.startswith(today))
    done = bool(is_today and ok)
    note_prefix = "最近回复" if ok else "最近失败"
    return {
        "state": "ok" if done else ("error" if (is_today and not ok) else "pending"),
        "badge": "今日已活跃" if done else ("今日失败" if is_today else "今日未活跃"),
        "metrics": [["今日", "已完成" if done else ("失败" if is_today else "待跑")], ["上次", (last_time or "-")[-8:]]],
        "note": ("%s：%s" % (note_prefix, reply[:60])) if reply else "每天 09:10 自动对话一次（deepseek-v4.1-flash）",
        "last": {"time": last_time or "", "result": "OK" if ok else "ERROR",
                 "result_text": "成功" if ok else "失败", "report": reply[:120]} if last_time else None,
    }


COLLECTORS = {
    "workbuddy": collect_workbuddy,
    "cbiy": collect_cbiy,
    "cby": collect_cby,
    "qoder_cn": collect_qoder_cn,
    "qoder_global": collect_qoder_global,
}


def collect_one(task):
    last = parse_log(task["log"])
    task_with_last = dict(task, last=last)
    item = {
        "key": task["key"], "group": task["group"], "name": task["name"],
        "state": "unknown", "badge": "未知", "metrics": [], "note": "",
        "account": "", "last": last,
    }
    try:
        item.update(COLLECTORS[task["kind"]](task_with_last))
    except subprocess.TimeoutExpired:
        item.update({"state": "error", "badge": "超时", "note": "采集超时"})
    except AuthError as exc:
        item.update({"state": "auth", "badge": "登录失效", "note": str(exc)[:200]})
    except Exception as exc:
        message = str(exc)
        auth = any(w in message.lower() for w in ("登录", "auth", "token", "凭据", "unauthorized"))
        item.update({"state": "auth" if auth else "error",
                     "badge": "登录失效" if auth else "异常",
                     "note": message[:200]})
    return item


def fetch_remote(host):
    try:
        req = _Req(host["url"], headers={"User-Agent": "signin-dashboard"})
        with _urlopen(req, timeout=45) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        if not isinstance(data, dict) or not data.get("groups"):
            raise ValueError("payload 不含 groups")
        return data
    except Exception as exc:
        return {"remote_error": "%s: %s" % (type(exc).__name__, exc)}


def merge_remote(payload, started):
    """把远端 payload 按 group 名称合并进本页：同类型签到放同一组，item 用 host 区分机器。"""
    groups = payload["groups"]
    by_name = {g["name"]: g for g in groups}
    summary = payload["summary"]
    for host in REMOTE_HOSTS:
        remote = fetch_remote(host)
        if remote.get("remote_error"):
            name = "%s 服务器" % host["name"]
            offline = {"key": "remote-%s" % host["name"], "group": name,
                       "name": "dashboard", "host": host["name"], "state": "error",
                       "badge": "离线", "metrics": [], "note": remote["remote_error"],
                       "account": "", "last": None}
            if name in by_name:
                by_name[name]["items"].append(offline)
            else:
                grp = {"name": name, "items": [offline]}
                groups.append(grp)
                by_name[name] = grp
            summary["broken"] += 1
            summary["total"] += 1
            continue
        rs = remote.get("summary") or {}
        for key in ("total", "done", "pending", "broken"):
            summary[key] = summary.get(key, 0) + (rs.get(key) or 0)
        for grp in remote.get("groups") or []:
            items = grp.get("items") or []
            for it in items:
                it["host"] = host["name"]
            name = grp.get("name") or "?"
            if name in by_name:
                by_name[name]["items"].extend(items)
            else:
                g2 = {"name": name, "items": items}
                groups.append(g2)
                by_name[name] = g2
    payload["elapsed"] = round(time.time() - started, 1)
    return payload


def build_payload():
    started = time.time()
    with ThreadPoolExecutor(max_workers=len(ACCOUNTS)) as pool:
        items = list(pool.map(collect_one, ACCOUNTS))
    for item in items:
        item["host"] = "96"
    order = []
    by_name = {}
    for item in items:
        gname = item["group"]
        if gname not in by_name:
            by_name[gname] = {"name": gname, "items": [item]}
            order.append(gname)
        else:
            by_name[gname]["items"].append(item)
    payload = {
        "generated_at": datetime.now(TZ_CN).strftime("%m-%d %H:%M:%S"),
        "elapsed": round(time.time() - started, 1),
        "summary": {
            "total": len(items),
            "done": sum(1 for i in items if i["state"] == "ok"),
            "pending": sum(1 for i in items if i["state"] == "pending"),
            "broken": sum(1 for i in items if i["state"] in ("auth", "error")),
        },
        "groups": [by_name[n] for n in order],
    }
    if REMOTE_HOSTS:
        payload = merge_remote(payload, started)
    return payload


STATE_LOCK = threading.Lock()
STATE = {"payload": None, "ts": 0.0, "refreshing": False}
# 只有在打开页面或点刷新时才查询；同一个快照在 TTL 内直接复用，不产生任何网络请求。
TTL_SECONDS = int(os.environ.get("DASHBOARD_TTL", "600"))
CACHE_FILE = SCRIPT_DIR / "dashboard_cache.json"


def load_cache():
    try:
        payload = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return payload if isinstance(payload, dict) and payload.get("groups") else None


def save_cache(payload):
    try:
        tmp = CACHE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        os.chmod(tmp, 0o600)
        tmp.replace(CACHE_FILE)
    except OSError:
        pass


def refresh_cache():
    with STATE_LOCK:
        if STATE["refreshing"]:
            busy = True
        else:
            busy = False
            STATE["refreshing"] = True
    if busy:
        return
    try:
        payload = build_payload()
        payload["cached_at"] = time.time()
        save_cache(payload)
        with STATE_LOCK:
            STATE["payload"] = payload
            STATE["ts"] = payload["cached_at"]
    except Exception:
        traceback.print_exc()
    finally:
        with STATE_LOCK:
            STATE["refreshing"] = False


def ensure_fresh(force=False):
    if STATE["payload"] is None:
        cached = load_cache()
        if cached:
            STATE["payload"] = cached
            STATE["ts"] = float(cached.get("cached_at") or 0)
    age = time.time() - STATE["ts"]
    if force or STATE["payload"] is None or age > TTL_SECONDS:
        if not STATE["refreshing"]:
            refresh_cache()
        else:
            for _ in range(240):
                if not STATE["refreshing"]:
                    break
                time.sleep(0.25)
    with STATE_LOCK:
        return STATE["payload"]


class Handler(BaseHTTPRequestHandler):
    server_version = "SigninBoard/1.0"

    def log_message(self, fmt, *args):
        return

    def _send(self, code, body, content_type):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            self._send(200, HTML, "text/html; charset=utf-8")
        elif path.startswith("/api/status"):
            self._send(200, json.dumps(ensure_fresh(), ensure_ascii=False),
                       "application/json; charset=utf-8")
        elif path.startswith("/health"):
            self._send(200, "ok", "text/plain")
        else:
            self._send(404, "not found", "text/plain")

    def do_POST(self):
        if self.path.startswith("/api/refresh"):
            self._send(200, json.dumps(ensure_fresh(force=True), ensure_ascii=False),
                       "application/json; charset=utf-8")
        else:
            self._send(404, "not found", "text/plain")


HTML = r"""<!DOCTYPE html>
<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>签到总览</title>
<style>
:root{
  --bg:#f5f6f8; --panel:#fff; --text:#111827; --muted:#6b7280; --line:#e5e7eb;
  --ok:#16a34a; --okbg:#e9f7ee; --pending:#d97706; --pendingbg:#fdf3e3;
  --warn:#ea580c; --warnbg:#fdeee3; --bad:#dc2626; --badbg:#fdeaea; --unknown:#6b7280; --unknownbg:#eef0f3;
  --accent:#4f6ef7;
}
@media (prefers-color-scheme: dark){
  :root{ --bg:#0f1115; --panel:#171a21; --text:#e8eaed; --muted:#9aa0aa; --line:#272b34;
    --okbg:#12281b; --pendingbg:#2a2110; --warnbg:#2a1a10; --badbg:#2a1414; --unknownbg:#1f232b;
    --ok:#4ade80; --pending:#fbbf24; --warn:#fb923c; --bad:#f87171; }
}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font:14px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif}
.wrap{max-width:1180px;margin:0 auto;padding:20px 18px 48px}
header{display:flex;align-items:flex-end;justify-content:space-between;gap:12px;flex-wrap:wrap;margin-bottom:18px}
h1{font-size:20px;margin:0;letter-spacing:.2px}
.brand{display:flex;align-items:baseline;gap:10px}
.brand .sub{color:var(--muted);font-size:12px}
.actions{display:flex;align-items:center;gap:12px;color:var(--muted);font-size:12px}
button{border:1px solid var(--line);background:var(--panel);color:var(--text);padding:7px 14px;border-radius:9px;font-size:13px;cursor:pointer}
button:hover{border-color:var(--accent);color:var(--accent)}
button:disabled{opacity:.6;cursor:default}
.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin-bottom:22px}
.stat{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:12px 14px}
.stat .v{font-size:24px;font-weight:650;line-height:1.1}
.stat .k{color:var(--muted);font-size:12px;margin-top:4px}
.stat.ok .v{color:var(--ok)} .stat.pending .v{color:var(--pending)} .stat.bad .v{color:var(--bad)}
.group{margin-bottom:24px}
.ghead{display:flex;align-items:center;gap:8px;margin:0 2px 10px}
.ghead h2{font-size:14px;margin:0;font-weight:600}
.ghead span{color:var(--muted);font-size:12px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:12px}
.card{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:14px 15px;display:flex;flex-direction:column;gap:12px;min-height:150px}
.card.ok{border-top:3px solid var(--ok)} .card.pending{border-top:3px solid var(--pending)}
.card.warn{border-top:3px solid var(--warn)} .card.auth,.card.error{border-top:3px solid var(--bad)}
.card.unknown{border-top:3px solid var(--unknown)}
.chead{display:flex;justify-content:space-between;align-items:flex-start;gap:10px}
.cname{font-size:15px;font-weight:620}
.cacc{font-size:12px;color:var(--muted);margin-top:2px}
.badge{font-size:11.5px;padding:3px 9px;border-radius:999px;white-space:nowrap;font-weight:600}
.badge.ok{color:var(--ok);background:var(--okbg)} .badge.pending{color:var(--pending);background:var(--pendingbg)}
.badge.warn{color:var(--warn);background:var(--warnbg)} .badge.auth,.badge.error{color:var(--bad);background:var(--badbg)}
.badge.unknown{color:var(--unknown);background:var(--unknownbg)}
.metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(70px,1fr));gap:8px}
.metric{background:var(--bg);border-radius:9px;padding:8px 10px}
.metric .mv{font-size:15px;font-weight:640;line-height:1.2;white-space:nowrap}
.metric .ml{font-size:11px;color:var(--muted);margin-top:2px}
.chip{display:inline-block;font-size:10px;color:var(--accent);background:color-mix(in srgb, var(--accent) 14%, transparent);border-radius:5px;padding:1.5px 7px;margin-right:7px;font-weight:650;vertical-align:1.5px}
.note{font-size:12px;color:var(--muted);min-height:16px;word-break:break-all}
.foot{margin-top:auto;display:flex;justify-content:space-between;gap:8px;color:var(--muted);font-size:11.5px;border-top:1px dashed var(--line);padding-top:9px}
.banner{display:none;background:var(--badbg);color:var(--bad);border:1px solid var(--bad);padding:10px 12px;border-radius:10px;margin-bottom:14px;font-size:13px}
.skeleton{color:var(--muted);text-align:center;padding:60px 0}
.tip{color:var(--muted);font-size:12px;text-align:center;margin:26px 0 0}
@media (max-width:640px){ .stats{grid-template-columns:repeat(2,1fr)} .wrap{padding:16px 12px 40px} }
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div class="brand"><h1>签到总览</h1><span class="sub">按类型分组 · 96 / 242</span></div>
    <div class="actions"><span id="updated">加载中…</span><button id="refresh">刷新数据</button></div>
  </header>
  <div class="banner" id="banner"></div>
  <div class="stats" id="stats"></div>
  <div id="content" class="skeleton">正在采集各账号状态，首次约需几秒…</div>
  <p class="tip">按签到类型分组，卡片左上角标签区分来源机器（96 / 242）。WorkBuddy 与 cby 共用同一组 CodeBuddy 账号，因此任务数多于账号数。数据来自本机采集与 242 的 dashboard 聚合；打开页面时 10 分钟内复用缓存，超过 10 分钟或点“刷新数据”才会重新查询。</p>
</div>
<script>
function esc(v){ return String(v == null ? '' : v).replace(/[&<>"']/g, function(c){ return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]; }); }

function stat(label, value, cls){
  return '<div class="stat ' + cls + '"><div class="v">' + esc(value) + '</div><div class="k">' + esc(label) + '</div></div>';
}

function card(item){
  var metrics = (item.metrics || []).map(function(m){
    return '<div class="metric"><div class="mv">' + esc(m[1]) + '</div><div class="ml">' + esc(m[0]) + '</div></div>';
  }).join('');
  var last = item.last ? ('最近：' + esc(item.last.time) + ' · ' + esc(item.last.result_text || item.last.result)) : '暂无运行记录';
  var host = item.host ? '<span class="chip">' + esc(item.host) + '</span>' : '';
  var account = item.account ? '<div class="cacc">' + esc(item.account) + '</div>' : '';
  return '<article class="card ' + esc(item.state) + '">' +
    '<div class="chead"><div><div class="cname">' + host + esc(item.name) + '</div>' + account + '</div>' +
    '<span class="badge ' + esc(item.state) + '">' + esc(item.badge) + '</span></div>' +
    '<div class="metrics">' + metrics + '</div>' +
    '<div class="note">' + esc(item.note || '') + '</div>' +
    '<div class="foot"><span>' + last + '</span><span>' + esc(item.key) + '</span></div>' +
    '</article>';
}

function render(data){
  var s = data.summary || {};
  document.getElementById('stats').innerHTML =
    stat('今日已完成任务', (s.done || 0) + ' / ' + (s.total || 0), 'ok') +
    stat('待处理', s.pending || 0, 'pending') +
    stat('掉线 / 异常', s.broken || 0, 'bad') +
    stat('采集耗时', (data.elapsed || 0) + 's', '');
  var html = '';
  (data.groups || []).forEach(function(g){
    html += '<section class="group"><div class="ghead"><h2>' + esc(g.name) + '</h2><span>' + g.items.length + ' 项</span></div><div class="grid">' +
      g.items.map(card).join('') + '</div></section>';
  });
  document.getElementById('content').innerHTML = html;
  var age = data.cached_at ? Math.max(0, Math.floor(Date.now() / 1000 - data.cached_at)) : null;
  var ago = age == null ? '' : (age < 60 ? '刚刚' : (age < 3600 ? Math.floor(age / 60) + ' 分钟前' : Math.floor(age / 3600) + ' 小时前'));
  document.getElementById('updated').textContent = '数据 ' + ago + ' · ' + (data.generated_at || '--');
}

function setBanner(text){
  var b = document.getElementById('banner');
  if(!text){ b.style.display = 'none'; return; }
  b.textContent = text; b.style.display = 'block';
}

function load(force){
  var btn = document.getElementById('refresh');
  btn.disabled = true;
  setBanner('');
  fetch(force ? '/api/refresh' : '/api/status', {method: force ? 'POST' : 'GET', cache:'no-store'})
    .then(function(r){ if(!r.ok) throw new Error('HTTP ' + r.status); return r.json(); })
    .then(function(d){ render(d); })
    .catch(function(e){ setBanner('读取失败：' + e.message + '（将自动重试）'); })
    .finally(function(){ btn.disabled = false; });
}

document.getElementById('refresh').addEventListener('click', function(){ load(true); });
load(false);
</script>
</body>
</html>
"""


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", nargs="?", default="serve", choices=["serve", "selftest"])
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8787)
    args = parser.parse_args()

    if args.action == "selftest":
        print(json.dumps(build_payload(), ensure_ascii=False, indent=2))
        return 0

    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print("dashboard listening on http://%s:%s" % (args.host, args.port), flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())