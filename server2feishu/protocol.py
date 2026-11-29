from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from typing import Any

SCHEMA_REQUEST = "server2feishu.request/v1"
SCHEMA_REPORT = "server2feishu.report/v1"
MAX_REPORT_BYTES = 65536
MAX_LINES = 200
MAX_LINE_CHARS = 512
MAX_TITLE_CHARS = 200
STATUSES = ("ok", "warn", "error")
NOTIFY_MODES = ("inherit", "always", "change", "error", "never")


class ProtocolError(Exception):
    pass


@dataclass(frozen=True)
class Report:
    plugin: str
    status: str
    title: str
    lines: tuple[str, ...]
    metrics: dict[str, Any]
    fingerprint: str
    notify: str
    cooldown_seconds: int


def build_request(
    plugin: str,
    run_id: str,
    fired_at: str,
    timeout_seconds: int,
    options: dict[str, Any],
) -> dict[str, Any]:
    return {
        "schema": SCHEMA_REQUEST,
        "run_id": run_id,
        "plugin": plugin,
        "fired_at": fired_at,
        "timeout_seconds": timeout_seconds,
        "options": options,
    }


def parse_report(raw: bytes | str, expected_plugin: str) -> Report:
    if isinstance(raw, bytes):
        if len(raw) > MAX_REPORT_BYTES:
            raise ProtocolError(f"报告超过 {MAX_REPORT_BYTES} 字节")
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ProtocolError(f"报告不是 UTF-8：{exc}") from exc
    else:
        text = raw
        if len(text.encode("utf-8")) > MAX_REPORT_BYTES:
            raise ProtocolError(f"报告超过 {MAX_REPORT_BYTES} 字节")
    text = text.strip()
    if not text:
        raise ProtocolError("报告为空")
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise ProtocolError(f"报告不是合法 JSON：{exc}") from exc
    if not isinstance(data, dict):
        raise ProtocolError("报告必须是 JSON 对象")
    if data.get("schema") != SCHEMA_REPORT:
        raise ProtocolError(f"schema 必须为 {SCHEMA_REPORT}")
    plugin = data.get("plugin")
    if plugin != expected_plugin:
        raise ProtocolError(f"plugin 必须为 {expected_plugin}")
    status = data.get("status")
    if status not in STATUSES:
        raise ProtocolError("status 必须是 ok、warn、error 之一")
    title = data.get("title")
    if not isinstance(title, str) or not title.strip():
        raise ProtocolError("title 必须是非空字符串")
    if len(title) > MAX_TITLE_CHARS:
        raise ProtocolError(f"title 不能超过 {MAX_TITLE_CHARS} 字符")
    raw_lines = data.get("lines", [])
    if not isinstance(raw_lines, list):
        raise ProtocolError("lines 必须是数组")
    if len(raw_lines) > MAX_LINES:
        raise ProtocolError(f"lines 不能超过 {MAX_LINES} 行")
    lines: list[str] = []
    for index, line in enumerate(raw_lines):
        if not isinstance(line, str):
            raise ProtocolError(f"lines[{index}] 必须是字符串")
        if len(line) > MAX_LINE_CHARS:
            raise ProtocolError(f"lines[{index}] 不能超过 {MAX_LINE_CHARS} 字符")
        lines.append(line)
    metrics_raw = data.get("metrics", {})
    if not isinstance(metrics_raw, dict):
        raise ProtocolError("metrics 必须是对象")
    metrics: dict[str, Any] = {}
    for key, value in metrics_raw.items():
        if not isinstance(key, str):
            raise ProtocolError("metrics 的键必须是字符串")
        if isinstance(value, float) and not math.isfinite(value):
            raise ProtocolError(f"metrics.{key} 不能是 NaN 或无穷大")
        if value is not None and not isinstance(value, (str, int, float, bool)):
            raise ProtocolError(f"metrics.{key} 必须是标量")
        metrics[key] = value
    fingerprint = data.get("fingerprint")
    if fingerprint is None:
        digest = hashlib.sha256((title + "\n" + "\n".join(lines)).encode("utf-8")).hexdigest()
        fingerprint = digest[:32]
    if not isinstance(fingerprint, str) or not fingerprint:
        raise ProtocolError("fingerprint 必须是非空字符串")
    if len(fingerprint) > 512:
        raise ProtocolError("fingerprint 不能超过 512 字符")
    notify = data.get("notify", "inherit")
    if notify not in NOTIFY_MODES:
        raise ProtocolError("notify 必须是 inherit、always、change、error、never 之一")
    cooldown = data.get("cooldown_seconds", 0)
    if not isinstance(cooldown, int) or isinstance(cooldown, bool) or cooldown < 0:
        raise ProtocolError("cooldown_seconds 必须是大于等于 0 的整数")
    return Report(
        plugin=plugin,
        status=status,
        title=title,
        lines=tuple(lines),
        metrics=metrics,
        fingerprint=fingerprint,
        notify=notify,
        cooldown_seconds=cooldown,
    )