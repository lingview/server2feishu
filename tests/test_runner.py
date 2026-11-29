import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from server2feishu.config import PluginConfig
from server2feishu.runner import run_plugin

NOW = datetime(2026, 11, 29, 9, 0, tzinfo=timezone.utc)


class RunnerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def script(self, name, body):
        path = self.base / name
        path.write_text(body, encoding="utf-8")
        return path

    def plugin(self, command, timeout=10, name="demo"):
        return PluginConfig(
            name=name,
            command=tuple(command),
            interval_seconds=60,
            timeout_seconds=timeout,
            notify="always",
            enabled=True,
            cooldown_seconds=0,
            notify_recovery=True,
            env_passthrough=(),
            options={},
            cwd=self.base,
        )

    def test_ok(self):
        path = self.script(
            "ok.py",
            "import json, sys\n"
            "request = json.load(sys.stdin)\n"
            "report = {'schema': 'server2feishu.report/v1', 'plugin': request['plugin'], 'status': 'ok', 'title': '标题', 'lines': ['第一行']}\n"
            "sys.stdout.buffer.write(json.dumps(report, ensure_ascii=False).encode('utf-8') + b'\\n')\n",
        )
        result = run_plugin(self.plugin([sys.executable, str(path)]), "run-1", NOW)
        self.assertEqual(result.outcome, "ok")
        self.assertEqual(result.report.title, "标题")
        self.assertEqual(result.exit_code, 0)
        self.assertGreaterEqual(result.duration_ms, 0)

    def test_exit_error(self):
        path = self.script("exit.py", "import sys\nprint('boom', file=sys.stderr)\nsys.exit(3)\n")
        result = run_plugin(self.plugin([sys.executable, str(path)]), "run-2", NOW)
        self.assertEqual(result.outcome, "exit_error")
        self.assertEqual(result.exit_code, 3)
        self.assertIn("boom", result.stderr_head)
        self.assertIsNone(result.report)

    def test_timeout(self):
        path = self.script("slow.py", "import time\ntime.sleep(5)\n")
        result = run_plugin(self.plugin([sys.executable, str(path)], timeout=1), "run-3", NOW)
        self.assertEqual(result.outcome, "timeout")
        self.assertLess(result.duration_ms, 4000)

    def test_bad_json(self):
        path = self.script("garbage.py", "print('hello')\n")
        result = run_plugin(self.plugin([sys.executable, str(path)]), "run-4", NOW)
        self.assertEqual(result.outcome, "bad_output")
        self.assertIn("JSON", result.detail)

    def test_wrong_plugin(self):
        path = self.script(
            "wrong.py",
            "print('{\"schema\": \"server2feishu.report/v1\", \"plugin\": \"other\", \"status\": \"ok\", \"title\": \"t\"}')\n",
        )
        result = run_plugin(self.plugin([sys.executable, str(path)]), "run-5", NOW)
        self.assertEqual(result.outcome, "bad_output")

    def test_spawn_error(self):
        result = run_plugin(self.plugin(["s2f-no-such-binary-xyz"]), "run-6", NOW)
        self.assertEqual(result.outcome, "spawn_error")

    def test_options_passed_through(self):
        path = self.script(
            "options.py",
            "import json, sys\n"
            "request = json.load(sys.stdin)\n"
            "print(json.dumps({'schema': 'server2feishu.report/v1', 'plugin': request['plugin'], 'status': 'ok', 'title': request['options'].get('marker', 'none'), 'lines': []}, ensure_ascii=False))\n",
        )
        plugin = PluginConfig(
            name="demo",
            command=(sys.executable, str(path)),
            interval_seconds=60,
            timeout_seconds=10,
            notify="always",
            enabled=True,
            cooldown_seconds=0,
            notify_recovery=True,
            env_passthrough=(),
            options={"marker": "ok"},
            cwd=self.base,
        )
        result = run_plugin(plugin, "run-7", NOW)
        self.assertEqual(result.outcome, "ok")
        self.assertEqual(result.report.title, "ok")


if __name__ == "__main__":
    unittest.main()