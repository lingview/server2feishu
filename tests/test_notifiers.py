import base64
import hashlib
import hmac
import os
import unittest

from server2feishu.config import NotifierConfig
from server2feishu.notifiers.base import NotifierError
from server2feishu.notifiers.feishu import FeishuNotifier, sign
from server2feishu.notifiers.webhook import WebhookNotifier


def make_config(secret_env="S2F_TEST_SECRET"):
    return NotifierConfig(
        kind="feishu",
        webhook_url_env="S2F_TEST_URL",
        secret_env=secret_env,
        max_chars=1800,
        retry=1,
        timeout_seconds=2,
    )


class FeishuNotifierTest(unittest.TestCase):
    def tearDown(self):
        for key in ("S2F_TEST_URL", "S2F_TEST_SECRET"):
            os.environ.pop(key, None)

    def test_sign(self):
        expected = base64.b64encode(hmac.new(b"1700000000\nsecret", b"", hashlib.sha256).digest()).decode()
        self.assertEqual(sign("secret", "1700000000"), expected)

    def test_payload_without_secret(self):
        os.environ["S2F_TEST_URL"] = "https://example.invalid/hook"
        notifier = FeishuNotifier(make_config(secret_env=None))
        payload = notifier.build_payload("文本")
        self.assertEqual(payload["msg_type"], "text")
        self.assertEqual(payload["content"]["text"], "文本")
        self.assertNotIn("sign", payload)
        self.assertNotIn("timestamp", payload)

    def test_payload_with_secret(self):
        os.environ["S2F_TEST_URL"] = "https://example.invalid/hook"
        os.environ["S2F_TEST_SECRET"] = "secret"
        notifier = FeishuNotifier(make_config())
        payload = notifier.build_payload("文本")
        self.assertIn("timestamp", payload)
        self.assertEqual(payload["sign"], sign("secret", payload["timestamp"]))

    def test_missing_url(self):
        with self.assertRaises(NotifierError):
            FeishuNotifier(make_config(secret_env=None))


class WebhookNotifierTest(unittest.TestCase):
    def tearDown(self):
        os.environ.pop("S2F_TEST_URL", None)

    def test_missing_url(self):
        config = NotifierConfig(
            kind="webhook",
            webhook_url_env="S2F_TEST_URL",
            secret_env=None,
            max_chars=1800,
            retry=1,
            timeout_seconds=2,
        )
        with self.assertRaises(NotifierError):
            WebhookNotifier(config)


if __name__ == "__main__":
    unittest.main()