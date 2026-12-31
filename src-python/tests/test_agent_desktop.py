"""agent-desktop 适配层的测试：不依赖真机/真 app，靠打桩验证命令拼装与解析。

真实能力（无头语义点击、不移动鼠标）由现场实测覆盖，不在这里重复。
运行：.venv/bin/python -m unittest tests.test_agent_desktop -v
"""
from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from rpa_backend import agent_desktop as ad  # noqa: E402


def _fake_run(stdout_obj: dict, *, returncode: int = 0, stderr: str = ""):
    class P:
        pass
    p = P()
    p.returncode = returncode
    p.stdout = json.dumps(stdout_obj)
    p.stderr = stderr
    return p


class AgentDesktopTests(unittest.TestCase):
    def test_cli_missing_reports_unavailable(self):
        with mock.patch.object(ad, "_cli_path", lambda: None):
            out = ad.available()
        self.assertFalse(out["available"])
        self.assertIn("agent-desktop", out["reason"])

    def test_available_parses_permissions(self):
        payload = _fake_run({
            "version": "2.7", "ok": True,
            "data": {
                "version": "1.4.1", "platform": "macos",
                "permissions": {"accessibility": {"state": "granted"},
                                "screen_recording": {"state": "granted"}},
                "session": {"state": "unlocked"},
            },
        })
        with mock.patch.object(ad, "_cli_path", lambda: "/fake/agent-desktop"), \
             mock.patch.object(subprocess, "run", lambda *a, **k: payload):
            out = ad.available()
        self.assertTrue(out["available"])
        self.assertEqual(out["version"], "1.4.1")
        self.assertEqual(out["permissions"]["accessibility"]["state"], "granted")

    def test_snapshot_returns_refs(self):
        payload = _fake_run({
            "ok": True,
            "data": {
                "app": "计算器", "snapshot_id": "ss1", "ref_count": 26, "complete": True,
                "window": {"id": "w-1", "title": "计算器"},
                "tree": {"children": [{"ref_id": "@ss1:e1", "role": "button", "name": "7"}]},
            },
        })
        with mock.patch.object(ad, "_cli_path", lambda: "/fake/agent-desktop"), \
             mock.patch.object(subprocess, "run", lambda *a, **k: payload):
            out = ad.snapshot("计算器")
        self.assertEqual(out["snapshotId"], "ss1")
        self.assertEqual(out["refCount"], 26)
        self.assertEqual(out["tree"]["children"][0]["ref_id"], "@ss1:e1")

    def test_find_builds_selector_flags(self):
        seen = {}

        def fake(args, timeout=60.0):
            seen["args"] = args
            return {"ok": True, "data": {"match": {"ref_id": "@s1:e1", "name": "7"}}}

        with mock.patch.object(ad, "_run", fake):
            out = ad.find(app="计算器", role="button", name="7", first=True)
        self.assertEqual(out["match"]["ref_id"], "@s1:e1")
        self.assertEqual(seen["args"][:2], ["find", "--app"])
        self.assertIn("--first", seen["args"])
        self.assertIn("--role", seen["args"])
        self.assertIn("--name", seen["args"])

    def test_click_reports_delivery_disposition(self):
        def fake(args, timeout=60.0):
            return {
                "ok": True,
                "data": {
                    "effect": "not_observed",
                    "disposition": {"delivery": "delivered_unverified", "retry": "unsafe"},
                    "steps": [{"label": "AXPress", "mechanism": "semantic_api", "outcome": "succeeded"}],
                },
            }
        with mock.patch.object(ad, "_run", fake):
            out = ad.click("@s1:e1")
        self.assertTrue(out["ok"])
        self.assertEqual(out["effect"], "not_observed")
        self.assertEqual(out["delivery"], "delivered_unverified")
        self.assertEqual(out["retry"], "unsafe")
        self.assertEqual(out["steps"][0]["mechanism"], "semantic_api")

    def test_write_operations_unify_result_shape(self):
        def fake(args, timeout=60.0):
            return {"ok": True, "data": {"effect": "confirmed",
                                         "disposition": {"delivery": "delivered_verified",
                                                         "retry": "safe"}}}
        with mock.patch.object(ad, "_run", fake):
            outs = [
                ad.set_value("@s1:e1", "x"),
                ad.type_text("@s1:e1", "x"),
                ad.select("@s1:e1", "x"),
                ad.toggle("@s1:e1"),
                ad.focus("@s1:e1"),
            ]
        for out in outs:
            self.assertEqual(out["effect"], "confirmed")
            self.assertEqual(out["delivery"], "delivered_verified")
            self.assertEqual(out["retry"], "safe")

    def test_error_is_structured(self):
        payload = _fake_run({
            "ok": False,
            "error": {"code": "POLICY_DENIED",
                      "message": "interaction policy: physical route",
                      "details": {"kind": "headed_required"}},
        })
        with mock.patch.object(ad, "_cli_path", lambda: "/fake/agent-desktop"), \
             mock.patch.object(subprocess, "run", lambda *a, **k: payload):
            with self.assertRaises(ad.AgentDesktopError) as ei:
                ad.click("@s1:e1")
        self.assertEqual(ei.exception.code, "POLICY_DENIED")
        self.assertEqual(ei.exception.data["kind"], "headed_required")

    def test_non_json_output_is_reported(self):
        class P:
            returncode = 0
            stdout = "usage: agent-desktop ..."
            stderr = ""
        with mock.patch.object(ad, "_cli_path", lambda: "/fake/agent-desktop"), \
             mock.patch.object(subprocess, "run", lambda *a, **k: P()):
            with self.assertRaises(ad.AgentDesktopError) as ei:
                ad.list_windows()
        self.assertEqual(ei.exception.code, "E_AD_PARSE")

    def test_timeout_is_reported(self):
        def boom(*a, **k):
            raise subprocess.TimeoutExpired(cmd="agent-desktop", timeout=1)
        with mock.patch.object(ad, "_cli_path", lambda: "/fake/agent-desktop"), \
             mock.patch.object(subprocess, "run", boom):
            with self.assertRaises(ad.AgentDesktopError) as ei:
                ad.snapshot("微信")
        self.assertEqual(ei.exception.code, "E_AD_TIMEOUT")

    def test_get_and_is_pass_property(self):
        seen = []

        def fake(args, timeout=60.0):
            seen.append(args)
            return {"ok": True, "data": {"value": "42"}}

        with mock.patch.object(ad, "_run", fake):
            self.assertEqual(ad.get("@s1:e1", prop="value")["value"], "42")
            ad.is_state("@s1:e1", prop="enabled")
        self.assertEqual(seen[0][-2:], ["--property", "value"])
        self.assertEqual(seen[1][-2:], ["--property", "enabled"])


if __name__ == "__main__":
    unittest.main()
