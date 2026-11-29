from __future__ import annotations

import os
import time

from ..config import NotifierConfig
from .base import Notifier, NotifierError, PushResult
from .http import post_json


class WebhookNotifier(Notifier):
    name = "webhook"

    def __init__(self, cfg: NotifierConfig):
        self.cfg = cfg
        self.url = os.environ.get(cfg.webhook_url_env, "").strip()
        if not self.url:
            raise NotifierError(f"环境变量 {cfg.webhook_url_env} 未设置")

    def send(self, text: str) -> PushResult:
        attempts = max(1, self.cfg.retry)
        result = PushResult(False, None, "", "未发送")
        for attempt in range(attempts):
            try:
                http_code, body = post_json(self.url, {"text": text}, self.cfg.timeout_seconds)
            except Exception as exc:
                result = PushResult(False, None, "", repr(exc))
            else:
                ok = 200 <= http_code < 300
                result = PushResult(ok, http_code, body[:500], None if ok else body[:500])
                if ok:
                    return result
            if attempt + 1 < attempts:
                time.sleep(min(2**attempt, 4))
        return result