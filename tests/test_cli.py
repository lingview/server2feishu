import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

OK_PLUGIN = (
    "import json, sys\n"
    "request = json.load(sys.stdin)\n"
    "report = {'schema': 'server2feishu.report/v1', 'plugin': request['plugin'], 'status': 'ok', 'title': '标题', 'lines': ['第一行']}\n"
    "sys.stdout.buffer.write(json.dumps(report, ensure_ascii=False).encode('utf-8') + b'\\n')\n"
)


class CliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.script = self.base / "ok.py"
        self.script.write_text(OK_PLUGIN, encoding="utf-8")
        self.config = self.base / "config.toml"
        self.config.write_text(
            f"""
[notifier]
type = "feishu"
webhook_url_env = "S2F_UNUSED"

[[plugin]]
name = "demo"
command = ["{Path(sys.executable).as_posix()}", "{self.script.as_posix()}"]
interval_seconds = 60
timeout_seconds = 20
notify = "always"
""",
            encoding="utf-8",
        )

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *args):
        env = dict(os.environ)
        env["PYTHONPATH"] = str(REPO) + os.pathsep + env.get("PYTHONPATH", "")
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"
        return subprocess.run(
            [sys.executable, "-m", "server2feishu", *args],
            cwd=str(REPO),
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=env,
            timeout=60,
        )

    def test_validate(self):
        result = self.run_cli("validate", "--config", str(self.config))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("配置有效", result.stdout)
        self.assertIn("demo", result.stdout)

    def test_run_once_dry_run(self):
        result = self.run_cli("run-once", "--config", str(self.config), "--plugin", "demo", "--dry-run")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("插件：demo", result.stdout)
        self.assertIn("标题", result.stdout)
        self.assertIn("第一行", result.stdout)

    def test_run_once_json(self):
        result = self.run_cli("run-once", "--config", str(self.config), "--plugin", "demo", "--dry-run", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(data["outcome"], "ok")
        self.assertEqual(data["status"], "ok")
        self.assertFalse(data["sent"])

    def test_unknown_plugin(self):
        result = self.run_cli("run-once", "--config", str(self.config), "--plugin", "nope", "--dry-run")
        self.assertEqual(result.returncode, 2)
        self.assertIn("未找到插件", result.stderr)

    def test_bad_config(self):
        bad = self.base / "bad.toml"
        bad.write_text("[[plugin]]\nname = \"x\"\n", encoding="utf-8")
        result = self.run_cli("validate", "--config", str(bad))
        self.assertEqual(result.returncode, 2)
        self.assertIn("配置错误", result.stderr)


if __name__ == "__main__":
    unittest.main()