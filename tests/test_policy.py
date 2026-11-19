import json
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from server2feishu.config import PluginConfig
from server2feishu.policy import decide
from server2feishu.protocol import parse_report
from server2feishu.state import PluginState

NOW = datetime(2026, 11, 29, 9, 0, tzinfo=timezone(timedelta(hours=8)))


def make_plugin(**overrides):
    data = {
        "name": "demo",
        "command": ("x",),
        "interval_seconds": 600,
        "timeout_seconds": 10,
        "notify": "always",
        "enabled": True,
        "cooldown_seconds": 0,
        "notify_recovery": True,
        "env_passthrough": (),
        "options": {},
        "cwd": Path("."),
    }
    data.update(overrides)
    return PluginConfig(**data)


def make_report(status="ok", fingerprint="f1", notify="inherit", cooldown=0):
    return parse_report(
        json.dumps(
            {
                "schema": "server2feishu.report/v1",
                "plugin": "demo",
                "status": status,
                "title": "标题",
                "lines": ["一行"],
                "fingerprint": fingerprint,
                "notify": notify,
                "cooldown_seconds": cooldown,
            },
            ensure_ascii=False,
        ),
        "demo",
    )


def make_state(**overrides):
    data = {
        "plugin": "demo",
        "last_run_at": NOW.isoformat(timespec="seconds"),
        "last_status": "ok",
        "last_fingerprint": "f1",
        "last_push_at": NOW.isoformat(timespec="seconds"),
        "last_push_ok": 1,
        "consecutive_failures": 0,
    }
    data.update(overrides)
    return PluginState(**data)


class DecideTest(unittest.TestCase):
    def test_always(self):
        decision = decide(make_plugin(notify="always"), make_report(), make_state(), NOW)
        self.assertTrue(decision.send)

    def test_never(self):
        decision = decide(make_plugin(notify="never"), make_report(), make_state(), NOW)
        self.assertFalse(decision.send)

    def test_change_first_run(self):
        decision = decide(make_plugin(notify="change"), make_report(), None, NOW)
        self.assertTrue(decision.send)

    def test_change_same_fingerprint(self):
        decision = decide(make_plugin(notify="change"), make_report(), make_state(), NOW)
        self.assertFalse(decision.send)

    def test_change_new_fingerprint(self):
        decision = decide(make_plugin(notify="change"), make_report(fingerprint="f2"), make_state(), NOW)
        self.assertTrue(decision.send)

    def test_error_ok(self):
        decision = decide(make_plugin(notify="error"), make_report(), make_state(), NOW)
        self.assertFalse(decision.send)

    def test_error_warn(self):
        decision = decide(make_plugin(notify="error"), make_report(status="warn"), make_state(), NOW)
        self.assertTrue(decision.send)

    def test_error_recovered(self):
        decision = decide(
            make_plugin(notify="error"),
            make_report(),
            make_state(last_status="error"),
            NOW,
        )
        self.assertTrue(decision.send)
        self.assertEqual(decision.reason, "recovered")

    def test_error_recovered_disabled(self):
        decision = decide(
            make_plugin(notify="error", notify_recovery=False),
            make_report(),
            make_state(last_status="error"),
            NOW,
        )
        self.assertFalse(decision.send)

    def test_report_overrides_plugin_mode(self):
        decision = decide(make_plugin(notify="change"), make_report(notify="always"), make_state(), NOW)
        self.assertTrue(decision.send)

    def test_report_never_wins(self):
        decision = decide(make_plugin(notify="always"), make_report(notify="never"), make_state(), NOW)
        self.assertFalse(decision.send)

    def test_cooldown_blocks(self):
        plugin = make_plugin(notify="always", cooldown_seconds=300)
        state = make_state(last_push_at=(NOW - timedelta(seconds=100)).isoformat(timespec="seconds"))
        decision = decide(plugin, make_report(), state, NOW)
        self.assertFalse(decision.send)
        self.assertIn("cooldown", decision.reason)

    def test_cooldown_expires(self):
        plugin = make_plugin(notify="always", cooldown_seconds=300)
        state = make_state(last_push_at=(NOW - timedelta(seconds=400)).isoformat(timespec="seconds"))
        decision = decide(plugin, make_report(), state, NOW)
        self.assertTrue(decision.send)

    def test_cooldown_ignores_new_fingerprint(self):
        plugin = make_plugin(notify="always", cooldown_seconds=300)
        state = make_state(last_push_at=(NOW - timedelta(seconds=100)).isoformat(timespec="seconds"))
        decision = decide(plugin, make_report(fingerprint="f2"), state, NOW)
        self.assertTrue(decision.send)

    def test_report_cooldown_used(self):
        plugin = make_plugin(notify="always", cooldown_seconds=0)
        state = make_state(last_push_at=(NOW - timedelta(seconds=100)).isoformat(timespec="seconds"))
        decision = decide(plugin, make_report(cooldown=300), state, NOW)
        self.assertFalse(decision.send)


if __name__ == "__main__":
    unittest.main()