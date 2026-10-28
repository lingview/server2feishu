from __future__ import annotations

import json
import os
import signal
import subprocess
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from .config import PluginConfig
from .protocol import MAX_REPORT_BYTES, ProtocolError, Report, build_request, parse_report

ENV_KEYS = (
    "PATH",
    "LANG",
    "LC_ALL",
    "TZ",
    "HOME",
    "TMPDIR",
    "TEMP",
    "TMP",
    "SYSTEMROOT",
    "COMSPEC",
    "PATHEXT",
    "USERPROFILE",
)


@dataclass(frozen=True)
class RunResult:
    outcome: str
    report: Report | None
    exit_code: int | None
    duration_ms: int
    stderr_head: str
    detail: str


def _plugin_env(plugin: PluginConfig) -> dict[str, str]:
    env = {key: os.environ[key] for key in ENV_KEYS if key in os.environ}
    for key in plugin.env_passthrough:
        if key in os.environ:
            env[key] = os.environ[key]
    return env


def _head(raw: bytes, limit: int = 2048) -> str:
    return raw[:limit].decode("utf-8", "replace").strip()


def _ms(started: float) -> int:
    return int((time.monotonic() - started) * 1000)


def _terminate(proc: subprocess.Popen) -> None:
    try:
        if os.name == "posix":
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        else:
            proc.kill()
    except (ProcessLookupError, PermissionError):
        pass


def run_plugin(plugin: PluginConfig, run_id: str, fired_at: datetime) -> RunResult:
    request = build_request(
        plugin.name,
        run_id,
        fired_at.isoformat(timespec="seconds"),
        plugin.timeout_seconds,
        plugin.options,
    )
    payload = (json.dumps(request, ensure_ascii=False) + "\n").encode("utf-8")
    kwargs: dict[str, Any] = {}
    if os.name == "posix":
        kwargs["start_new_session"] = True
    else:
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    started = time.monotonic()
    try:
        proc = subprocess.Popen(
            list(plugin.command),
            cwd=str(plugin.cwd),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=_plugin_env(plugin),
            **kwargs,
        )
    except OSError as exc:
        return RunResult("spawn_error", None, None, 0, "", str(exc))
    try:
        stdout, stderr = proc.communicate(payload, timeout=plugin.timeout_seconds)
    except subprocess.TimeoutExpired:
        _terminate(proc)
        stdout, stderr = proc.communicate()
        return RunResult(
            "timeout",
            None,
            proc.returncode,
            _ms(started),
            _head(stderr),
            f"超过 {plugin.timeout_seconds} 秒未返回",
        )
    duration = _ms(started)
    stderr_head = _head(stderr)
    if proc.returncode != 0:
        return RunResult("exit_error", None, proc.returncode, duration, stderr_head, f"退出码 {proc.returncode}")
    if len(stdout) > MAX_REPORT_BYTES:
        return RunResult("bad_output", None, 0, duration, stderr_head, f"stdout 超过 {MAX_REPORT_BYTES} 字节")
    try:
        report = parse_report(stdout, plugin.name)
    except ProtocolError as exc:
        return RunResult("bad_output", None, 0, duration, stderr_head, str(exc))
    return RunResult("ok", report, 0, duration, stderr_head, "")