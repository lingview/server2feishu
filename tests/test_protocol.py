import json
import unittest

from server2feishu.protocol import MAX_LINE_CHARS, MAX_LINES, MAX_REPORT_BYTES, ProtocolError, parse_report


def payload(**overrides):
    data = {
        "schema": "server2feishu.report/v1",
        "plugin": "demo",
        "status": "ok",
        "title": "标题",
        "lines": ["第一行"],
    }
    data.update(overrides)
    return data


def dump(**overrides):
    return json.dumps(payload(**overrides), ensure_ascii=False)


class ParseReportTest(unittest.TestCase):
    def test_minimal(self):
        report = parse_report(dump(), "demo")
        self.assertEqual(report.plugin, "demo")
        self.assertEqual(report.status, "ok")
        self.assertEqual(report.title, "标题")
        self.assertEqual(report.lines, ("第一行",))
        self.assertEqual(report.notify, "inherit")
        self.assertEqual(report.cooldown_seconds, 0)
        self.assertEqual(len(report.fingerprint), 32)

    def test_bytes_input(self):
        report = parse_report(dump().encode("utf-8"), "demo")
        self.assertEqual(report.title, "标题")

    def test_explicit_fingerprint(self):
        report = parse_report(dump(fingerprint="abc"), "demo")
        self.assertEqual(report.fingerprint, "abc")

    def test_extra_fields_ignored(self):
        report = parse_report(dump(extra=1), "demo")
        self.assertEqual(report.status, "ok")

    def test_wrong_schema(self):
        with self.assertRaises(ProtocolError):
            parse_report(dump(schema="other/v1"), "demo")

    def test_wrong_plugin(self):
        with self.assertRaises(ProtocolError):
            parse_report(dump(plugin="other"), "demo")

    def test_bad_status(self):
        with self.assertRaises(ProtocolError):
            parse_report(dump(status="fatal"), "demo")

    def test_empty_title(self):
        with self.assertRaises(ProtocolError):
            parse_report(dump(title=""), "demo")

    def test_lines_not_list(self):
        with self.assertRaises(ProtocolError):
            parse_report(dump(lines="x"), "demo")

    def test_too_many_lines(self):
        with self.assertRaises(ProtocolError):
            parse_report(dump(lines=["x"] * (MAX_LINES + 1)), "demo")

    def test_line_too_long(self):
        with self.assertRaises(ProtocolError):
            parse_report(dump(lines=["x" * (MAX_LINE_CHARS + 1)]), "demo")

    def test_line_not_string(self):
        with self.assertRaises(ProtocolError):
            parse_report(dump(lines=[1]), "demo")

    def test_metrics_not_object(self):
        with self.assertRaises(ProtocolError):
            parse_report(dump(metrics=[]), "demo")

    def test_metrics_not_scalar(self):
        with self.assertRaises(ProtocolError):
            parse_report(dump(metrics={"x": {}}), "demo")

    def test_metrics_nan(self):
        with self.assertRaises(ProtocolError):
            parse_report(dump(metrics={"x": float("nan")}), "demo")

    def test_bad_notify(self):
        with self.assertRaises(ProtocolError):
            parse_report(dump(notify="sometimes"), "demo")

    def test_negative_cooldown(self):
        with self.assertRaises(ProtocolError):
            parse_report(dump(cooldown_seconds=-1), "demo")

    def test_bool_cooldown(self):
        with self.assertRaises(ProtocolError):
            parse_report(dump(cooldown_seconds=True), "demo")

    def test_empty_fingerprint(self):
        with self.assertRaises(ProtocolError):
            parse_report(dump(fingerprint=""), "demo")

    def test_too_large(self):
        with self.assertRaises(ProtocolError):
            parse_report(b"{" + b" " * MAX_REPORT_BYTES, "demo")

    def test_invalid_utf8(self):
        with self.assertRaises(ProtocolError):
            parse_report(b"\xff\xfe", "demo")

    def test_empty_body(self):
        with self.assertRaises(ProtocolError):
            parse_report("   ", "demo")

    def test_not_object(self):
        with self.assertRaises(ProtocolError):
            parse_report("[]", "demo")

    def test_not_json(self):
        with self.assertRaises(ProtocolError):
            parse_report("hello", "demo")


if __name__ == "__main__":
    unittest.main()