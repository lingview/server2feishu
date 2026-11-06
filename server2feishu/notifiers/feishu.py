from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time

from ..config import NotifierConfig
from .base import Notifier, NotifierError, PushResult
from .http import post_json


def sign(secret: str, timestamp: str) -> str:
    key = f"{timestamp}\n{secret}".encode("utf-8")
    digest = hmac.new(key, b"", digestmod=hashlib.sha256).digest()
    return base64.b64encode(digest).decode("utf-8")


def response_ok(http_code: int, body: str) -> bool:
    if not 200 <= http_code < 300:
        return False
    try:
        data = json.loads(body)
    except ValueError:
        return True
    if not isinstance(data, dict):
        return True
    code = data.get("code", data.get("StatusCode"))
    return code == 0 if code is not None else True


class FeishuNotifier(Notifier):
    name = "feishu"

    def __init__(self, cfg: NotifierConfig):
        self.cfg = cfg
        self.url = os.environ.get(cfg.webhook_url_env, "").strip()
        if not self.url:
            raise NotifierError(f"环境变量 {cfg.webhook_url_env} 未设置")
        self.secret = os.environ.get(cfg.secret_env, "").strip() if cfg.secret_env else ""

    def build_payload(self, text: str) -> dict:
        payload: dict = {"msg_type": "text", "content": {"text": text}}
        if self.secret:
            timestamp = str(int(time.time()))
            payload["timestamp"] = timestamp
            payload["sign"] = sign(self.secret, timestamp)
        return payload

    def send(self, text: str) -> PushResult:
        attempts = max(1, self.cfg.retry)
        result = PushResult(False, None, "", "未发送")
        for attempt in range(attempts):
            try:
                http_code, body = post_json(self.url, self.build_payload(text), self.cfg.timeout_seconds)
            except Exception as exc:
                result = PushResult(False, None, "", repr(exc))
            else:
                ok = response_ok(http_code, body)
                result = PushResult(ok, http_code, body[:500], None if ok else body[:500])
                if ok:
                    return result
            if attempt + 1 < attempts:
                time.sleep(min(2**attempt, 4))
        return result