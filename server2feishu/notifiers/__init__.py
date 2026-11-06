from __future__ import annotations

from ..config import NotifierConfig
from .base import Notifier, NotifierError, PushResult
from .feishu import FeishuNotifier
from .webhook import WebhookNotifier

__all__ = ["Notifier", "NotifierError", "PushResult", "create_notifier"]


def create_notifier(cfg: NotifierConfig) -> Notifier:
    if cfg.kind == "feishu":
        return FeishuNotifier(cfg)
    if cfg.kind == "webhook":
        return WebhookNotifier(cfg)
    raise NotifierError(f"未知通知类型：{cfg.kind}")