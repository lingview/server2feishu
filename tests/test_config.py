import os
import tempfile
import unittest
from pathlib import Path

from server2feishu.config import ConfigError, load_config

MINIMAL = """
[[plugin]]
name = "demo"
command = ["python", "demo.py"]
"""


class ConfigTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, text, name="config.toml"):
        path = self.base / name
        path.write_text(text, encoding="utf-8")
        return path

    def test_defaults(self):
        cfg = load_config(self.write(MINIMAL))
        self.assertEqual(cfg.service.tick_seconds, 5)
        self.assertEqual(cfg.service.state_dir, self.base / "state")
        self.assertEqual(cfg.service.log_level, "INFO")
        self.assertIsNone(cfg.service.env_file)
        self.assertEqual(cfg.notifier.kind, "feishu")
        self.assertEqual(cfg.notifier.webhook_url_env, "FEISHU_WEBHOOK_URL")
        self.assertEqual(cfg.notifier.secret_env, "FEISHU_SECRET")
        self.assertEqual(cfg.notifier.max_chars, 1800)
        self.assertEqual(cfg.notifier.retry, 3)
        plugin = cfg.plugins[0]
        self.assertEqual(plugin.interval_seconds, 3600)
        self.assertEqual(plugin.timeout_seconds, 60)
        self.assertEqual(plugin.notify, "always")
        self.assertTrue(plugin.enabled)
        self.assertEqual(plugin.cooldown_seconds, 0)
        self.assertTrue(plugin.notify_recovery)
        self.assertEqual(plugin.cwd, self.base)

    def test_custom_values(self):
        text = """
[service]
tick_seconds = 1
state_dir = "var"
log_level = "debug"

[notifier]
type = "webhook"
webhook_url_env = "HOOK"
secret_env = ""
max_chars = 500
retry = 1
timeout_seconds = 5

[[plugin]]
name = "a"
command = ["/bin/echo", "a"]
interval_seconds = 60
timeout_seconds = 3
notify = "change"
enabled = false
cooldown_seconds = 30
notify_recovery = false
env_passthrough = ["MYSQL_URL"]
cwd = "plugins/a"
[plugin.options]
root = "/tmp"
"""
        cfg = load_config(self.write(text))
        self.assertEqual(cfg.service.tick_seconds, 1)
        self.assertEqual(cfg.service.state_dir, self.base / "var")
        self.assertEqual(cfg.service.log_level, "DEBUG")
        self.assertEqual(cfg.notifier.kind, "webhook")
        self.assertIsNone(cfg.notifier.secret_env)
        plugin = cfg.plugins[0]
        self.assertEqual(plugin.notify, "change")
        self.assertFalse(plugin.enabled)
        self.assertEqual(plugin.env_passthrough, ("MYSQL_URL",))
        self.assertEqual(plugin.options, {"root": "/tmp"})
        self.assertEqual(plugin.cwd, self.base / "plugins" / "a")

    def test_env_file(self):
        key = "S2F_TEST_ENV_FILE"
        os.environ.pop(key, None)
        env = self.base / "push.env"
        env.write_text(f'{key}="value"\n', encoding="utf-8")
        text = """
[service]
env_file = "push.env"

[[plugin]]
name = "demo"
command = ["python", "demo.py"]
"""
        try:
            load_config(self.write(text))
            self.assertEqual(os.environ[key], "value")
        finally:
            os.environ.pop(key, None)

    def test_env_file_does_not_override(self):
        key = "S2F_TEST_ENV_KEEP"
        os.environ[key] = "existing"
        env = self.base / "push.env"
        env.write_text(f"{key}=new\n", encoding="utf-8")
        text = """
[service]
env_file = "push.env"

[[plugin]]
name = "demo"
command = ["python", "demo.py"]
"""
        try:
            load_config(self.write(text))
            self.assertEqual(os.environ[key], "existing")
        finally:
            os.environ.pop(key, None)

    def test_missing_file(self):
        with self.assertRaises(ConfigError):
            load_config(self.base / "nope.toml")

    def test_bad_toml(self):
        with self.assertRaises(ConfigError):
            load_config(self.write("not toml ["))

    def test_no_plugins(self):
        with self.assertRaises(ConfigError):
            load_config(self.write("[service]\ntick_seconds = 5\n"))

    def test_duplicate_plugin(self):
        text = """
[[plugin]]
name = "demo"
command = ["a"]

[[plugin]]
name = "demo"
command = ["b"]
"""
        with self.assertRaises(ConfigError):
            load_config(self.write(text))

    def test_empty_command(self):
        text = """
[[plugin]]
name = "demo"
command = []
"""
        with self.assertRaises(ConfigError):
            load_config(self.write(text))

    def test_bad_notify(self):
        text = """
[[plugin]]
name = "demo"
command = ["a"]
notify = "sometimes"
"""
        with self.assertRaises(ConfigError):
            load_config(self.write(text))

    def test_bad_notifier_type(self):
        text = """
[notifier]
type = "email"

[[plugin]]
name = "demo"
command = ["a"]
"""
        with self.assertRaises(ConfigError):
            load_config(self.write(text))

    def test_bad_log_level(self):
        text = """
[service]
log_level = "VERBOSE"

[[plugin]]
name = "demo"
command = ["a"]
"""
        with self.assertRaises(ConfigError):
            load_config(self.write(text))

    def test_bad_interval(self):
        text = """
[[plugin]]
name = "demo"
command = ["a"]
interval_seconds = 0
"""
        with self.assertRaises(ConfigError):
            load_config(self.write(text))


if __name__ == "__main__":
    unittest.main()