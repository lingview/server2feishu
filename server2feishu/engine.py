from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import datetime

from .config import Config, PluginConfig
from .notifiers.base import Notifier
from .policy import decide
from .render import render_text
from .runner import run_plugin
from .state import StateStore

logger = logging.getLogger("server2feishu.engine")


@dataclass(frozen=True)
class Execution:
    plugin: str
    outcome: str
    status: str | None
    sent: bool
    reason: str
    text: str | None
    detail: str


def _iso(moment: datetime) -> str:
    return moment.isoformat(timespec="seconds")


def execute(
    cfg: Config,
    plugin: PluginConfig,
    store: StateStore | None,
    fired_at: datetime,
    notifier: Notifier | None = None,
    force: bool = False,
    dry_run: bool = False,
) -> Execution:
    run_id = f"{fired_at:%Y%m%dT%H%M%S}-{uuid.uuid4().hex[:6]}"
    result = run_plugin(plugin, run_id, fired_at)
    if result.outcome != "ok":
        text = f"[server2feishu] 插件 {plugin.name} 执行失败：{result.detail}"
        if result.stderr_head:
            text += "\n" + result.stderr_head
        text = text[: cfg.notifier.max_chars]
        sent = False
        if not dry_run and store is not None:
            prev = store.get(plugin.name)
            first_failure = prev is None or prev.consecutive_failures == 0
            store.record_run(
                plugin.name,
                run_id,
                _iso(fired_at),
                result.outcome,
                "error",
                None,
                result.exit_code,
                result.duration_ms,
                result.detail or result.stderr_head,
            )
            store.mark(plugin.name, _iso(fired_at), "error", failures_delta=1)
            if first_failure and notifier is not None:
                push = notifier.send(text)
                store.record_push(
                    plugin.name,
                    run_id,
                    _iso(datetime.now().astimezone()),
                    notifier.name,
                    push.ok,
                    push.http_code,
                    push.head,
                    "plugin_failure",
                )
                sent = push.ok
        logger.warning("插件 %s 执行失败：%s %s", plugin.name, result.outcome, result.detail)
        return Execution(plugin.name, result.outcome, "error", sent, "plugin_failure", text, result.detail)

    report = result.report
    if report is None:
        raise RuntimeError("runner 返回 ok 但缺少报告")
    decision = decide(plugin, report, store.get(plugin.name) if store is not None else None, fired_at)
    mode = plugin.notify if report.notify == "inherit" else report.notify
    send = decision.send
    reason = decision.reason
    if force and mode != "never":
        send = True
        reason = "forced"
    text: str | None = None
    sent = False
    if send:
        text = render_text(report, fired_at, cfg.notifier.max_chars)
        if not dry_run:
            if store is None:
                raise RuntimeError("非 dry-run 需要状态存储")
            if notifier is None:
                raise RuntimeError("非 dry-run 需要通知器")
            push = notifier.send(text)
            sent = push.ok
            store.record_push(
                plugin.name,
                run_id,
                _iso(datetime.now().astimezone()),
                notifier.name,
                push.ok,
                push.http_code,
                push.head,
                reason,
            )
            store.mark(
                plugin.name,
                _iso(fired_at),
                report.status,
                fingerprint=report.fingerprint if push.ok else None,
                push_at=_iso(fired_at) if push.ok else None,
                push_ok=1 if push.ok else 0,
                reset_failures=True,
            )
            if not push.ok:
                logger.error("插件 %s 推送失败：%s %s", plugin.name, push.http_code, push.error or push.head)
    elif not dry_run and store is not None:
        store.mark(plugin.name, _iso(fired_at), report.status, fingerprint=report.fingerprint, reset_failures=True)
    if not dry_run and store is not None:
        store.record_run(
            plugin.name,
            run_id,
            _iso(fired_at),
            result.outcome,
            report.status,
            report.fingerprint,
            result.exit_code,
            result.duration_ms,
            result.stderr_head or None,
        )
    return Execution(plugin.name, result.outcome, report.status, sent, reason, text, result.detail)