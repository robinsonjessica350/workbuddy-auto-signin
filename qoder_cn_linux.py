#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""qoder_cn_linux.py — Linux Qoder CN CLI 多账号自动签到包装器。

直接读取指定 Qoder CN CLI 配置目录（默认 ~/.qoder-cn，可通过环境变量
QODERCN_CONFIG_DIR 或 --config-dir 指定）下的 .auth/machine_id 与 .auth/user
加密会话，并复用 qoder_signin.py 完成每日 100 Credits 领取。

保持上游 qoder_signin.py 零修改，便于后续同步上游更新。

用法：
  python3 qoder_cn_linux.py auto [--config-dir DIR] [--dry-run] [--once]
  python3 qoder_cn_linux.py silent [--config-dir DIR] [--dry-run] [--once]
  python3 qoder_cn_linux.py status [--config-dir DIR]
  python3 qoder_cn_linux.py doctor [--config-dir DIR]
"""

import base64
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import qoder_signin as qoder  # noqa: E402

SECRET_KEYS = (
    "access_token",
    "security_oauth_token",
    "token",
    "refresh_token",
    "personal_access_token",
    "encrypt_user_info",
    "key",
)


def resolve_config_dir(config_dir=None):
    """解析 Qoder CN CLI 配置根目录，显式参数 > QODERCN_CONFIG_DIR > ~/.qoder-cn。"""
    raw = config_dir if config_dir is not None else os.environ.get("QODERCN_CONFIG_DIR")
    if isinstance(raw, str) and raw.strip():
        return Path(raw.strip()).expanduser(), True
    if isinstance(raw, Path):
        return raw.expanduser(), True
    return Path.home() / ".qoder-cn", config_dir is not None


def _decrypt_user_blob(machine_id, raw_text):
    """使用 .auth/machine_id 前 16 字节作为 AES-128-CBC key/iv 解密 .auth/user。"""
    try:
        from cryptography.hazmat.primitives import padding
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    except ImportError as exc:
        raise qoder.AuthFormatError(
            "缺少 cryptography 依赖，无法解密 Linux Qoder CN 会话（%s）" % exc
        ) from None

    mid = (machine_id or "").strip()
    if len(mid) < 16:
        raise qoder.AuthFormatError("machine_id 长度不足 16 字节，无法解密会话")

    key = mid[:16].encode("utf-8")
    if len(key) != 16:
        raise qoder.AuthFormatError("machine_id 前 16 字符不是单字节编码，无法作为 AES-128 密钥")

    payload = (raw_text or "").strip()
    if not payload:
        raise qoder.AuthFormatError(".auth/user 内容为空")

    try:
        ciphertext = base64.b64decode(payload, validate=True)
    except Exception as exc:
        raise qoder.AuthFormatError(".auth/user Base64 解码失败（%s）" % type(exc).__name__) from None

    if not ciphertext or len(ciphertext) % 16 != 0:
        raise qoder.AuthFormatError(".auth/user 密文长度异常")

    try:
        decryptor = Cipher(algorithms.AES(key), modes.CBC(key)).decryptor()
        padded = decryptor.update(ciphertext) + decryptor.finalize()
        unpadder = padding.PKCS7(128).unpadder()
        plaintext = unpadder.update(padded) + unpadder.finalize()
        data = json.loads(plaintext.decode("utf-8"))
    except Exception as exc:
        raise qoder.AuthFormatError(
            ".auth/user 解密或解析失败（%s）" % type(exc).__name__
        ) from None

    if not isinstance(data, dict):
        raise qoder.AuthFormatError(".auth/user 内容不是 JSON 对象")
    return data


def _register_secrets(data):
    for key in SECRET_KEYS:
        val = data.get(key)
        if isinstance(val, str) and val.strip():
            qoder._sensitive_values.add(val.strip())


def _epoch_to_iso(value):
    if isinstance(value, (int, float)) and value > 0:
        return datetime.fromtimestamp(value, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return None


def _read_cli_auth_once(root):
    auth_dir = root / ".auth"
    mid_file = auth_dir / "machine_id"
    user_file = auth_dir / "user"

    if not user_file.is_file():
        raise qoder.NoAuthError(
            "Qoder CN 尚未登录（%s），请先运行对应的登录命令" % root,
            looked_in=[str(user_file)],
        )
    if not mid_file.is_file():
        raise qoder.NoAuthError(
            "未找到 machine_id（%s），请先运行对应的登录命令" % mid_file,
            looked_in=[str(mid_file)],
        )

    try:
        machine_id = mid_file.read_text(encoding="utf-8")
        raw_user = user_file.read_text(encoding="utf-8")
    except OSError as exc:
        raise qoder.AuthFormatError(
            "读取 Qoder CN 凭据文件失败（%s）" % type(exc).__name__,
            looked_in=[str(auth_dir)],
        ) from None

    data = _decrypt_user_blob(machine_id, raw_user)
    _register_secrets(data)

    token = (
        data.get("access_token")
        or data.get("security_oauth_token")
        or data.get("token")
        or ""
    )
    if not isinstance(token, str) or not token.strip():
        raise qoder.AuthFormatError(
            "解密成功但会话里没有 access_token",
            looked_in=[str(user_file)],
        )
    token = token.strip()
    qoder._sensitive_values.add(token)

    expires_at = _epoch_to_iso(data.get("expire_time"))
    if not expires_at and isinstance(data.get("expiresAt"), str):
        expires_at = data.get("expiresAt")

    return {
        "token": token,
        "expiresAt": expires_at,
        "account": str(data.get("name") or data.get("uid") or "").strip() or None,
        "uid": str(data.get("uid") or "").strip() or None,
        "_auth_dir": None,
        "_config_dir": str(root),
        "source": "cli_auth",
    }


def load_cli_session(config_dir=None, attempts=3):
    """读取并解密 Linux Qoder CN CLI 本地登录态，写入期间短暂重试。"""
    root, explicit = resolve_config_dir(config_dir)
    last = None
    for i in range(attempts):
        try:
            return _read_cli_auth_once(root)
        except qoder.NoAuthError as exc:
            # 只有未显式隔离配置目录时，才允许回退到环境变量 QODER_TOKEN，
            # 防止多账号运行时意外串用环境变量里的主号令牌。
            if not explicit:
                env_token = (os.environ.get("QODER_TOKEN") or "").strip()
                if env_token:
                    qoder._sensitive_values.add(env_token)
                    return {
                        "token": env_token,
                        "expiresAt": None,
                        "account": None,
                        "uid": None,
                        "_auth_dir": None,
                        "_config_dir": str(root),
                        "source": "env",
                    }
            raise exc
        except (OSError, ValueError, qoder.AuthFormatError) as exc:
            last = exc
            if i + 1 < attempts:
                time.sleep(0.25)
    raise last


def _attach_meta(out, sess, root):
    if sess.get("account"):
        out["account"] = sess["account"]
    out["config_dir"] = sess.get("_config_dir") or str(root)
    return out


def run_doctor(config_dir=None):
    root, _ = resolve_config_dir(config_dir)
    out = {
        "result": "OK",
        "version": qoder.VERSION,
        "platform": sys.platform,
        "config_dir": str(root),
        "needs_attention": False,
    }
    try:
        sess = load_cli_session(config_dir=config_dir)
    except qoder.NoAuthError as exc:
        out.update(qoder._result("NO_AUTH", str(exc), looked_in=exc.looked_in or None))
        return out
    except qoder.QoderAuthError as exc:
        out.update(qoder._result("AUTH_ERROR", str(exc), looked_in=exc.looked_in or None))
        return out

    out["token_source"] = sess.get("source", "cli_auth")
    if sess.get("account"):
        out["account"] = sess["account"]
    out["token_expires_at"] = sess.get("expiresAt")
    out["decrypted"] = sess.get("source") == "cli_auth"

    if qoder._token_expired(sess):
        out.update(
            qoder._result(
                "AUTH_REJECTED",
                "登录态已于 %s 过期，请重新运行 qdy / qdy2 / qdy3 login"
                % sess.get("expiresAt"),
            )
        )
        return out

    report = "登录态可读"
    if sess.get("account"):
        report += "（%s）" % sess["account"]
    expires = qoder._parse_iso(sess.get("expiresAt"))
    if expires:
        report += "，有效期至 %s" % expires.astimezone(qoder.TZ_CN).strftime("%Y-%m-%d %H:%M")
    out["report"] = report
    return out


def _find_peer_campaigns(current_root, base_url):
    """当本账号 /campaigns 为空时，尝试从本机其他已登录账号同步今日的活动 ID。"""
    known_roots = [
        Path.home() / ".qoder-cn",
        Path.home() / ".qoder-cn-acc2",
        Path.home() / ".qoder-cn-acc3",
    ]
    now = time.time()
    for root in known_roots:
        if root.resolve() == current_root.resolve():
            continue
        try:
            peer_sess = _read_cli_auth_once(root)
            peer_api = qoder.Api(peer_sess["token"], base_url, {})
            code, payload, _ = peer_api.campaigns(retry=False)
            if code == 200 and isinstance(payload, dict):
                picked = qoder.select_campaigns(payload, now)
                candidates = picked["todo"] + picked["claimed"]
                if candidates:
                    return candidates
        except Exception:
            continue
    return []


def _claim_single_campaign(api, campaign, retry=True, dry_run=False):
    cid = campaign.get("campaignId")
    key = campaign.get("campaignKey") or cid or "?"
    amount = qoder._amount(campaign)
    if dry_run:
        return qoder._result("DRY_RUN", "[dry-run] 发现可用活动 %s（%s）" % (qoder._credits_text(amount), key), campaign=key, credits=amount)

    code, body, err = api.claim(cid, retry=retry)
    data = body.get("data") if isinstance(body, dict) and isinstance(body.get("data"), dict) else body
    if code == 200 and isinstance(data, dict):
        status = data.get("status")
        if status == "CLAIMED":
            claimed_amount = qoder._amount(data) or amount
            report = "成功领取 %s（%s" % (qoder._credits_text(claimed_amount), key)
            if data.get("replayed"):
                report += "，幂等重复"
            report += "）"
            valid = qoder._validity(campaign)
            if valid:
                report += "，" + valid
            return qoder._result("CLAIMED", report, http=code, campaign=key, credits=claimed_amount)
        if data.get("failureCode") in ("SAME_PERSON_ALREADY_CLAIMED", "RISK_BLOCKED") or status == "BLOCKED":
            fcode = data.get("failureCode") or "BLOCKED"
            if fcode == "RISK_BLOCKED":
                desc = "领取被服务端风控拦截（RISK_BLOCKED）"
            elif fcode == "SAME_PERSON_ALREADY_CLAIMED":
                desc = "同一个人今日已在其他账号领取（SAME_PERSON_ALREADY_CLAIMED）"
            else:
                desc = "领取被服务端拒绝（status=%s, code=%s）" % (status, fcode)
            return qoder._result(
                "BLOCKED",
                desc,
                http=code,
                campaign=key,
                failure_code=fcode,
                needs_attention=True,
            )
    return None


def claim_with_peer_fallback(api, current_root, base_url, retry=True, dry_run=False):
    out = qoder.claim_once(api, retry=retry, dry_run=dry_run)
    if out.get("result") in ("INACTIVE", "PENDING"):
        peer_campaigns = _find_peer_campaigns(current_root, base_url)
        for pc in peer_campaigns:
            attempt = _claim_single_campaign(api, pc, retry=retry, dry_run=dry_run)
            if attempt:
                return attempt
    return out


def run(action, dry_run=False, once=False, base_url=None, config_dir=None):
    root, _ = resolve_config_dir(config_dir)
    if action not in ("auto", "silent", "status", "doctor"):
        out = qoder._result(
            "ERROR",
            "未知命令：%s（可用：auto / silent / status / doctor）" % action,
            config_dir=str(root),
        )
        qoder.emit(out, action)
        return 2

    if action == "doctor":
        out = run_doctor(config_dir=config_dir)
        qoder.emit(out, action)
        if out.get("result") == "OK":
            return 0
        return 2 if out.get("result") == "NO_AUTH" else 1

    try:
        sess = load_cli_session(config_dir=config_dir)
    except qoder.NoAuthError as exc:
        out = qoder._result("NO_AUTH", str(exc), looked_in=exc.looked_in or None, config_dir=str(root))
        qoder.emit(out, action)
        return 2
    except qoder.QoderAuthError as exc:
        out = qoder._result("AUTH_ERROR", str(exc), looked_in=exc.looked_in or None, config_dir=str(root))
        qoder.emit(out, action)
        return 1

    if qoder._token_expired(sess):
        out = qoder._result(
            "AUTH_REJECTED",
            "登录态已于 %s 过期，请重新运行 qdy / qdy2 / qdy3 login" % sess.get("expiresAt"),
            token_expires_at=sess.get("expiresAt"),
        )
        _attach_meta(out, sess, root)
        qoder.emit(out, action)
        return 1

    api = qoder.Api(
        sess["token"],
        base_url or os.environ.get("QODER_BASE_URL") or qoder.DEFAULT_BASE_URL,
        {},
    )

    if action == "status":
        out, code = qoder.run_status(api)
        if sess.get("expiresAt"):
            out["token_expires_at"] = sess["expiresAt"]
        _attach_meta(out, sess, root)
        qoder.emit(out, action)
        return code

    out = claim_with_peer_fallback(
        api,
        root,
        base_url or os.environ.get("QODER_BASE_URL") or qoder.DEFAULT_BASE_URL,
        retry=not once,
        dry_run=dry_run,
    )
    if sess.get("expiresAt"):
        out["token_expires_at"] = sess["expiresAt"]
    _attach_meta(out, sess, root)
    quiet = out.get("result") in qoder.QUIET_RESULTS and not out.get("needs_attention")
    qoder.emit(out, action, quiet=quiet)
    return 0 if out.get("result") in ("CLAIMED", "ALREADY", "INACTIVE", "DRY_RUN", "BLOCKED") else 1


def _parse_argv(argv):
    dry_run = False
    once = False
    config_dir = None
    positional = []
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg == "--dry-run":
            dry_run = True
        elif arg == "--once":
            once = True
        elif arg == "--config-dir":
            if i + 1 >= len(argv):
                raise ValueError("--config-dir 缺少目录参数")
            config_dir = argv[i + 1]
            i += 1
        elif arg.startswith("--config-dir="):
            config_dir = arg.split("=", 1)[1]
            if not config_dir:
                raise ValueError("--config-dir 不能为空")
        else:
            positional.append(arg)
        i += 1
    action = positional[0] if positional else "auto"
    if len(positional) > 1:
        raise ValueError("不支持的多余参数：%s" % " ".join(positional[1:]))
    return action, dry_run, once, config_dir


def main(argv=None):
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    try:
        action, dry_run, once, config_dir = _parse_argv(raw_argv)
    except ValueError as exc:
        qoder.emit(qoder._result("ERROR", str(exc)), "auto")
        return 2
    try:
        return run(action, dry_run=dry_run, once=once, config_dir=config_dir)
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        qoder.emit(
            {
                "result": "ERROR",
                "report": "脚本运行异常（%s）" % type(exc).__name__,
                "needs_attention": True,
            },
            action,
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
