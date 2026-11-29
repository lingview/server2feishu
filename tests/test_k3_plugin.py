import os
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from server2feishu.config import Config, NotifierConfig, PluginConfig, ServiceConfig
from server2feishu.engine import execute
from server2feishu.runner import run_plugin

REPO = Path(__file__).resolve().parents[1]
PLUGIN = REPO / "plugins" / "k3_progress" / "main.py"
NOW = datetime(2026, 11, 29, 9, 31, 0, tzinfo=timezone(timedelta(hours=8)))


def write_db(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE record(status TEXT, ecosystem TEXT)")
    conn.executemany("INSERT INTO record VALUES(?, ?)", rows)
    conn.commit()
    conn.close()


class K3PluginTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.enrich = self.root / "_sca_enrich"

    def tearDown(self):
        self.tmp.cleanup()

    def plugin(self, options, timeout=30):
        return PluginConfig(
            name="k3_progress",
            command=(sys.executable, str(PLUGIN)),
            interval_seconds=3600,
            timeout_seconds=timeout,
            notify="always",
            enabled=True,
            cooldown_seconds=0,
            notify_recovery=True,
            env_passthrough=(),
            options=options,
            cwd=REPO,
        )

    def run_plugin_once(self, options):
        return run_plugin(self.plugin(options), "k3-test", NOW)

    def test_counts_and_process_state(self):
        write_db(self.enrich / "k3-full-20261128" / "enrich.sqlite", [("ok", "cpan")] * 3 + [("ok", "maven")] * 2)
        write_db(self.enrich / "k3-shard-npm" / "enrich.sqlite", [("ok", "npm")] * 3)
        write_db(self.enrich / "k3-shard-go" / "enrich.sqlite", [("ok", "go")])
        pids = self.enrich / "k3-shards" / "pids.txt"
        pids.parent.mkdir(parents=True)
        pids.write_text(f"cpan 0\nnpm {os.getpid()}\ngo 0\n", encoding="utf-8")
        result = self.run_plugin_once(
            {
                "root": str(self.root),
                "total_target": 100,
                "targets": {"cpan": 3, "npm": 5, "go": 2},
            }
        )
        self.assertEqual(result.outcome, "ok")
        report = result.report
        self.assertEqual(report.status, "warn")
        self.assertEqual(
            report.lines,
            (
                "总进度： 9.0%",
                "",
                "cpan富化进度： 100%",
                "npm富化进度： 60%",
                "go富化进度： 50%（未运行）",
                "",
                "注意：go 进程未运行",
            ),
        )
        self.assertEqual(report.metrics["total"], 9)
        self.assertEqual(report.metrics["target"], 100)
        self.assertEqual(report.fingerprint, "k3:9:go:")

    def test_cpan_exemption(self):
        write_db(self.enrich / "k3-full-20261128" / "enrich.sqlite", [("ok", "cpan")] * 3)
        pids = self.enrich / "k3-shards" / "pids.txt"
        pids.parent.mkdir(parents=True)
        pids.write_text("cpan 0\n", encoding="utf-8")
        result = self.run_plugin_once({"root": str(self.root), "total_target": 100, "targets": {"cpan": 3}})
        self.assertEqual(result.report.status, "ok")
        self.assertNotIn("（未运行）", "\n".join(result.report.lines))
        self.assertEqual(result.report.lines[0], "总进度： 3.0%")

    def test_missing_pids_file(self):
        write_db(self.enrich / "k3-full-20261128" / "enrich.sqlite", [("ok", "cpan")] * 3)
        result = self.run_plugin_once({"root": str(self.root), "total_target": 100, "targets": {"cpan": 3}})
        self.assertEqual(result.report.status, "warn")
        self.assertIn("未找到进程清单，无法判断进程存活", result.report.lines)

    def test_dry_run_engine_text(self):
        write_db(self.enrich / "k3-full-20261128" / "enrich.sqlite", [("ok", "cpan")] * 3)
        pids = self.enrich / "k3-shards" / "pids.txt"
        pids.parent.mkdir(parents=True)
        pids.write_text("cpan 0\n", encoding="utf-8")
        plugin = self.plugin({"root": str(self.root), "total_target": 100, "targets": {"cpan": 3}})
        cfg = Config(
            path=REPO / "config.toml",
            base_dir=REPO,
            service=ServiceConfig(tick_seconds=5, state_dir=self.root / "state", log_level="INFO", env_file=None),
            notifier=NotifierConfig(
                kind="feishu",
                webhook_url_env="S2F_UNUSED",
                secret_env=None,
                max_chars=1800,
                retry=1,
                timeout_seconds=5,
            ),
            plugins=(plugin,),
        )
        result = execute(cfg, plugin, None, NOW, dry_run=True)
        self.assertEqual(result.outcome, "ok")
        self.assertFalse(result.sent)
        self.assertEqual(result.text.splitlines()[0], "秋风代码 K3 富化进度 2026-11-29 09:31:00")

    def test_dry_run_failure_text(self):
        script = self.root / "slow.py"
        script.write_text("import time\ntime.sleep(5)\n", encoding="utf-8")
        plugin = PluginConfig(
            name="demo",
            command=(sys.executable, str(script)),
            interval_seconds=60,
            timeout_seconds=1,
            notify="always",
            enabled=True,
            cooldown_seconds=0,
            notify_recovery=True,
            env_passthrough=(),
            options={},
            cwd=self.root,
        )
        cfg = Config(
            path=REPO / "config.toml",
            base_dir=REPO,
            service=ServiceConfig(tick_seconds=5, state_dir=self.root / "state", log_level="INFO", env_file=None),
            notifier=NotifierConfig(
                kind="feishu",
                webhook_url_env="S2F_UNUSED",
                secret_env=None,
                max_chars=1800,
                retry=1,
                timeout_seconds=5,
            ),
            plugins=(plugin,),
        )
        result = execute(cfg, plugin, None, NOW, dry_run=True)
        self.assertEqual(result.outcome, "timeout")
        self.assertTrue(result.text.startswith("[server2feishu] 插件 demo 执行失败"))


if __name__ == "__main__":
    unittest.main()