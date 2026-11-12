#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Unit tests for qoder_cn_linux.py."""

import base64
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

import qoder_cn_linux as qcn
import qoder_signin as qoder


def make_encrypted_user(machine_id, payload_dict):
    key = machine_id[:16].encode("utf-8")
    raw = json.dumps(payload_dict, ensure_ascii=False).encode("utf-8")
    padder = padding.PKCS7(128).padder()
    padded = padder.update(raw) + padder.finalize()
    encryptor = Cipher(algorithms.AES(key), modes.CBC(key)).encryptor()
    ct = encryptor.update(padded) + encryptor.finalize()
    return base64.b64encode(ct).decode("ascii")


class QoderCnLinuxTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / ".qoder-cn-acc2"
        self.auth = self.root / ".auth"
        self.auth.mkdir(parents=True)
        self.mid = "abcdef12-3456-7890-abcd-ef1234567890"
        (self.auth / "machine_id").write_text(self.mid, encoding="utf-8")
        patcher = mock.patch.object(qcn.time, "sleep")
        self.sleep = patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self):
        for s in ("dt-synth-acc2", "drt-synth-refresh"):
            qoder._sensitive_values.discard(s)

    def write_user(self, payload):
        (self.auth / "user").write_text(
            make_encrypted_user(self.mid, payload), encoding="utf-8"
        )

    def test_decrypts_valid_cli_session_and_redacts_secrets(self):
        future = int(time.time()) + 86400
        self.write_user({
            "uid": "uid-123",
            "name": "user2@example.com",
            "access_token": "dt-synth-acc2",
            "refresh_token": "drt-synth-refresh",
            "expire_time": future,
        })
        sess = qcn.load_cli_session(config_dir=self.root)
        self.assertEqual(sess["token"], "dt-synth-acc2")
        self.assertEqual(sess["account"], "user2@example.com")
        self.assertEqual(sess["_config_dir"], str(self.root))
        self.assertIn("dt-synth-acc2", qoder._sensitive_values)
        self.assertIn("drt-synth-refresh", qoder._sensitive_values)
        self.assertIn("[REDACTED]", qoder._redact("tok=dt-synth-acc2 ref=drt-synth-refresh"))

    def test_explicit_config_dir_does_not_leak_env_token_when_unlogged(self):
        with mock.patch.dict(os.environ, {
            "QODERCN_CONFIG_DIR": str(self.root),
            "QODER_TOKEN": "dt-acc1-leaked",
        }):
            with self.assertRaises(qoder.NoAuthError):
                qcn.load_cli_session()

    def test_default_dir_falls_back_to_env_token_if_not_isolated(self):
        absent_home = Path(self.temp.name) / "empty-home"
        absent_home.mkdir()
        with mock.patch.dict(os.environ, {"QODER_TOKEN": "dt-env-only"}, clear=False):
            os.environ.pop("QODERCN_CONFIG_DIR", None)
            with mock.patch.object(Path, "home", return_value=absent_home):
                sess = qcn.load_cli_session()
        self.assertEqual(sess["token"], "dt-env-only")
        self.assertEqual(sess["source"], "env")
        qoder._sensitive_values.discard("dt-env-only")

    def test_corrupted_blob_raises_auth_format_error(self):
        (self.auth / "user").write_text("not-valid-base64!!!", encoding="utf-8")
        with self.assertRaises(qoder.AuthFormatError):
            qcn.load_cli_session(config_dir=self.root)

    def test_wrong_machine_id_raises_auth_format_error(self):
        self.write_user({"access_token": "dt-synth-acc2"})
        (self.auth / "machine_id").write_text("9999999999999999-wrong", encoding="utf-8")
        with self.assertRaises(qoder.AuthFormatError):
            qcn.load_cli_session(config_dir=self.root)

    def test_missing_access_token_raises_auth_format_error(self):
        self.write_user({"name": "no-token-user"})
        with self.assertRaises(qoder.AuthFormatError):
            qcn.load_cli_session(config_dir=self.root)

    def test_expired_token_short_circuits_with_auth_rejected(self):
        self.write_user({
            "name": "expired@example.com",
            "access_token": "dt-synth-acc2",
            "expire_time": int(time.time()) - 3600,
        })
        captured = []
        with mock.patch.object(qoder, "emit", side_effect=lambda out, act, quiet=False: captured.append(out)), \
             mock.patch.object(qoder, "Api") as mock_api:
            code = qcn.run("auto", config_dir=self.root)
        self.assertEqual(code, 1)
        mock_api.assert_not_called()
        self.assertEqual(captured[0]["result"], "AUTH_REJECTED")
        self.assertEqual(captured[0]["account"], "expired@example.com")

    def test_doctor_and_auto_claim_with_mock_api(self):
        self.write_user({
            "name": "acc3@example.com",
            "access_token": "dt-synth-acc2",
            "expire_time": int(time.time()) + 86400,
        })
        doc = qcn.run_doctor(config_dir=self.root)
        self.assertEqual(doc["result"], "OK")
        self.assertEqual(doc["account"], "acc3@example.com")
        self.assertTrue(doc["decrypted"])

        captured = []
        fake_api = mock.Mock()
        with mock.patch.object(qoder, "Api", return_value=fake_api), \
             mock.patch.object(qoder, "claim_once", return_value={"result": "CLAIMED", "report": "ok", "needs_attention": False}), \
             mock.patch.object(qoder, "emit", side_effect=lambda out, act, quiet=False: captured.append((out, act, quiet))):
            code = qcn.run("silent", config_dir=self.root)
        self.assertEqual(code, 0)
        self.assertEqual(captured[0][0]["result"], "CLAIMED")
        self.assertEqual(captured[0][0]["account"], "acc3@example.com")
        self.assertFalse(captured[0][2])

    def test_parse_argv(self):
        self.assertEqual(qcn._parse_argv([]), ("auto", False, False, None))
        self.assertEqual(
            qcn._parse_argv(["silent", "--config-dir", "/tmp/a", "--dry-run", "--once"]),
            ("silent", True, True, "/tmp/a"),
        )
        self.assertEqual(
            qcn._parse_argv(["status", "--config-dir=/tmp/b"]),
            ("status", False, False, "/tmp/b"),
        )
        with self.assertRaises(ValueError):
            qcn._parse_argv(["auto", "--config-dir"])


if __name__ == "__main__":
    unittest.main()
