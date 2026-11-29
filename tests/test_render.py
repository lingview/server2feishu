import json
import unittest
from datetime import datetime, timedelta, timezone

from server2feishu.protocol import parse_report
from server2feishu.render import TRUNCATE_SUFFIX, render_text

FIRED = datetime(2026, 11, 29, 9, 31, 0, tzinfo=timezone(timedelta(hours=8)))


def make_report(**overrides):
    data = {
        "schema": "server2feishu.report/v1",
        "plugin": "k3_progress",
        "status": "ok",
        "title": "秋风代码 K3 富化进度",
        "lines": ["总进度： 8.8%", "", "npm富化进度： 3%"],
    }
    data.update(overrides)
    return parse_report(json.dumps(data, ensure_ascii=False), "k3_progress")


class RenderTest(unittest.TestCase):
    def test_exact_format(self):
        text = render_text(make_report(), FIRED, 1800)
        expected = "秋风代码 K3 富化进度 2026-11-29 09:31:00\n总进度： 8.8%\n\nnpm富化进度： 3%"
        self.assertEqual(text, expected)

    def test_no_lines(self):
        text = render_text(make_report(lines=[]), FIRED, 1800)
        self.assertEqual(text, "秋风代码 K3 富化进度 2026-11-29 09:31:00")

    def test_truncates(self):
        report = make_report(lines=["行" * 100] * 20)
        text = render_text(report, FIRED, 200)
        self.assertLessEqual(len(text), 200)
        self.assertTrue(text.endswith(TRUNCATE_SUFFIX))
        self.assertTrue(text.startswith("秋风代码 K3 富化进度 2026-11-29 09:31:00"))

    def test_tiny_budget(self):
        text = render_text(make_report(), FIRED, 1)
        self.assertLessEqual(len(text), 1)


if __name__ == "__main__":
    unittest.main()