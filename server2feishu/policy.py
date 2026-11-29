from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from .config import PluginConfig
from .protocol import Report
from .state import PluginState


@dataclass(frozen=True)
class Decision:
    send: bool
    reason: str


def decide(plugin: PluginConfig, report: Report, prev: PluginState | None, now: datetime) -> Decision:
    mode = plugin.notify if report.notify == "inherit" else report.notify
    if mode == "never":
        return Decision(False, "notify=never")
    if mode == "always":
        send = True
        reason = "always"
    elif mode == "change":
        send = prev is None or prev.last_fingerprint != report.fingerprint
        reason = "changed" if send else "unchanged"
    else:
        if report.status in ("warn", "error"):
            send = True
            reason = f"status={report.status}"
        elif prev is not None and prev.last_status in ("warn", "error") and plugin.notify_recovery:
            send = True
            reason = "recovered"
        else:
            send = False
            reason = "ok"
    if not send:
        return Decision(False, reason)
    cooldown = report.cooldown_seconds or plugin.cooldown_seconds
    if cooldown > 0 and prev is not None and prev.last_push_at and prev.last_fingerprint == report.fingerprint:
        elapsed = (now - datetime.fromisoformat(prev.last_push_at)).total_seconds()
        if elapsed < cooldown:
            return Decision(False, f"cooldown {int(cooldown - elapsed)}s")
    return Decision(True, reason)