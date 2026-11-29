import tempfile
import unittest
from pathlib import Path

from server2feishu.state import StateStore


class StateStoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = StateStore(Path(self.tmp.name) / "state.db")

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_missing(self):
        self.assertIsNone(self.store.get("demo"))

    def test_mark_and_get(self):
        self.store.mark("demo", "2026-11-29T09:00:00+08:00", "ok", fingerprint="f1", push_at="2026-11-29T09:00:00+08:00", push_ok=1)
        state = self.store.get("demo")
        self.assertEqual(state.last_status, "ok")
        self.assertEqual(state.last_fingerprint, "f1")
        self.assertEqual(state.last_push_ok, 1)
        self.assertEqual(state.consecutive_failures, 0)

    def test_mark_keeps_previous_values(self):
        self.store.mark("demo", "2026-11-29T09:00:00+08:00", "ok", fingerprint="f1", push_at="2026-11-29T09:00:00+08:00", push_ok=1)
        self.store.mark("demo", "2026-11-29T10:00:00+08:00", "ok")
        state = self.store.get("demo")
        self.assertEqual(state.last_fingerprint, "f1")
        self.assertEqual(state.last_push_at, "2026-11-29T09:00:00+08:00")

    def test_failure_streak(self):
        self.store.mark("demo", "2026-11-29T09:00:00+08:00", "error", failures_delta=1)
        self.store.mark("demo", "2026-11-29T09:01:00+08:00", "error", failures_delta=1)
        self.assertEqual(self.store.get("demo").consecutive_failures, 2)
        self.store.mark("demo", "2026-11-29T09:02:00+08:00", "ok", reset_failures=True)
        self.assertEqual(self.store.get("demo").consecutive_failures, 0)

    def test_record_run_and_push(self):
        self.store.record_run("demo", "run-1", "2026-11-29T09:00:00+08:00", "ok", "ok", "f1", 0, 120, None)
        self.store.record_push("demo", "run-1", "2026-11-29T09:00:00+08:00", "feishu", True, 200, "success", "always")
        runs = self.store.conn.execute("SELECT COUNT(*) FROM plugin_run").fetchone()[0]
        pushes = self.store.conn.execute("SELECT COUNT(*) FROM push_log").fetchone()[0]
        self.assertEqual(runs, 1)
        self.assertEqual(pushes, 1)


if __name__ == "__main__":
    unittest.main()