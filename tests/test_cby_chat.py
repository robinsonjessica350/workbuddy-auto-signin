#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Unit tests for cby_chat.py."""

import json
import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import cby_chat


class TestCbyChat(unittest.TestCase):

    def test_find_cby_with_env_var(self):
        with tempfile.NamedTemporaryFile(suffix=".sh", delete=False) as tf:
            tf.write(b"#!/bin/sh\nexit 0\n")
            temp_path = tf.name
        try:
            os.chmod(temp_path, 0o755)
            with patch.dict(os.environ, {"CBY_BIN": temp_path}):
                found = cby_chat.find_cby()
                self.assertEqual(found, temp_path)
        finally:
            os.remove(temp_path)

    @patch("cby_chat.signin")
    def test_get_heatmap_status_success(self, mock_signin):
        mock_signin.find_auth_file.return_value = ("/fake/auth", [])
        mock_signin.load_session.return_value = {"token": "test"}
        mock_signin.resolve_session.return_value = {"token": "test"}
        mock_signin.build_headers.return_value = {"Authorization": "Bearer test"}
        mock_signin.DEFAULT_ENDPOINT = "https://copilot.tencent.com"
        mock_signin.get.return_value = (200, {
            "data": {
                "today": {
                    "date": "2026-10-27",
                    "is_active": True,
                    "score": 3,
                    "status_text": "今日已活跃"
                }
            }
        })
        mock_signin.dig.side_effect = lambda obj, key: obj.get("data", {}).get(key)

        status = cby_chat.get_heatmap_status()
        self.assertTrue(status["available"])
        self.assertEqual(status["date"], "2026-10-27")
        self.assertTrue(status["is_active"])
        self.assertEqual(status["score"], 3)

    @patch("cby_chat.signin")
    def test_get_heatmap_status_no_auth(self, mock_signin):
        mock_signin.find_auth_file.return_value = (None, ["/looked/path"])
        status = cby_chat.get_heatmap_status()
        self.assertFalse(status["available"])
        self.assertIn("未找到 WorkBuddy 凭据文件", status["error"])

    @patch("cby_chat.find_cby")
    @patch("cby_chat.get_heatmap_status")
    @patch("cby_chat.execute_chat")
    @patch("cby_chat.log_event")
    def test_cmd_run_skips_when_already_active(self, mock_log, mock_exec, mock_status, mock_find):
        mock_find.return_value = "/bin/cby"
        mock_status.return_value = {
            "available": True,
            "is_active": True,
            "score": 4,
            "date": "2026-10-27"
        }

        args = MagicMock()
        args.force = False
        args.model = "hy3"
        args.prompt = ""
        args.timeout = 60

        ret = cby_chat.cmd_run(args, silent=True)
        self.assertEqual(ret, 0)
        mock_exec.assert_not_called()
        mock_log.assert_called_once()
        self.assertEqual(mock_log.call_args[0][0]["result"], "SKIPPED")

    @patch("cby_chat.find_cby")
    @patch("cby_chat.get_heatmap_status")
    @patch("cby_chat.execute_chat")
    @patch("cby_chat.log_event")
    def test_cmd_run_executes_when_forced_or_inactive(self, mock_log, mock_exec, mock_status, mock_find):
        mock_find.return_value = "/bin/cby"
        mock_status.side_effect = [
            {"available": True, "is_active": False, "score": 0, "date": "2026-10-27"},
            {"available": True, "is_active": True, "score": 1, "date": "2026-10-27"},
        ]
        mock_exec.return_value = "AI 回复内容"

        args = MagicMock()
        args.force = False
        args.model = "hy3"
        args.prompt = "测试问候"
        args.timeout = 60

        ret = cby_chat.cmd_run(args, silent=True)
        self.assertEqual(ret, 0)
        mock_exec.assert_called_once_with("/bin/cby", "hy3", "测试问候", timeout=60)
        mock_log.assert_called_once()
        self.assertEqual(mock_log.call_args[0][0]["result"], "SUCCESS")
        self.assertEqual(mock_log.call_args[0][0]["score_after"], 1)


if __name__ == "__main__":
    unittest.main()
