from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

NOTIFY_MODES = ("always", "change", "error", "never")
NOTIFIER_KINDS = ("feishu", "webhook")
LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class ServiceConfig:
    tick_seconds: int
    state_dir: Path
    log_level: str
    env_file: Path | None


@dataclass(frozen=True)
class NotifierConfig:
    kind: str
    webhook_url_env: str
    secret_env: str | None
    max_chars: int
    retry: int
    timeout_seconds: int


@dataclass(frozen=True)
class PluginConfig:
    name: str
    command: tuple[str, ...]
    interval_seconds: int
    timeout_seconds: int
    notify: str
    enabled: bool
    cooldown_seconds: int
    notify_recovery: bool
    env_passthrough: tuple[str, ...]
    options: dict[str, Any] = field(default_factory=dict)
    cwd: Path = Path(".")


@dataclass(frozen=True)
class Config:
    path: Path
    base_dir: Path
    service: ServiceConfig
    notifier: NotifierConfig
    plugins: tuple[PluginConfig, ...]


def _int(section: dict, key: str, default: int, minimum: int, where: str) -> int:
    value = section.get(key, default)
    if not isinstance(value, int) or isinstance(value, bool) or value < minimum:
        raise ConfigError(f"{where}.{key} 必须是大于等于 {minimum} 的整数")
    return value


def _bool(section: dict, key: str, default: bool, where: str) -> bool:
    value = section.get(key, default)
    if not isinstance(value, bool):
        raise ConfigError(f"{where}.{key} 必须是布尔值")
    return value


def _str(section: dict, key: str, default: str, where: str) -> str:
    value = section.get(key, default)
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{where}.{key} 必须是非空字符串")
    return value.strip()


def load_env_file(path: Path) -> None:
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if not key:
            continue
        os.environ.setdefault(key, value.strip().strip('"').strip("'"))


def load_config(path: Path) -> Config:
    path = path.resolve()
    if not path.is_file():
        raise ConfigError(f"配置文件不存在：{path}")
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"配置文件不是合法 TOML：{exc}") from exc
    base_dir = path.parent

    service_raw = data.get("service", {})
    if not isinstance(service_raw, dict):
        raise ConfigError("service 必须是表")
    state_dir_text = service_raw.get("state_dir", "state")
    if not isinstance(state_dir_text, str) or not state_dir_text.strip():
        raise ConfigError("service.state_dir 必须是非空字符串")
    state_dir = Path(state_dir_text)
    if not state_dir.is_absolute():
        state_dir = base_dir / state_dir
    env_file_text = service_raw.get("env_file")
    env_file: Path | None = None
    if env_file_text is not None:
        if not isinstance(env_file_text, str) or not env_file_text.strip():
            raise ConfigError("service.env_file 必须是非空字符串")
        env_file = Path(env_file_text)
        if not env_file.is_absolute():
            env_file = base_dir / env_file
    log_level = _str(service_raw, "log_level", "INFO", "service").upper()
    if log_level not in LOG_LEVELS:
        raise ConfigError(f"service.log_level 必须是 {'、'.join(LOG_LEVELS)} 之一")
    service = ServiceConfig(
        tick_seconds=_int(service_raw, "tick_seconds", 5, 1, "service"),
        state_dir=state_dir,
        log_level=log_level,
        env_file=env_file,
    )

    notifier_raw = data.get("notifier", {})
    if not isinstance(notifier_raw, dict):
        raise ConfigError("notifier 必须是表")
    kind = _str(notifier_raw, "type", "feishu", "notifier")
    if kind not in NOTIFIER_KINDS:
        raise ConfigError(f"notifier.type 必须是 {'、'.join(NOTIFIER_KINDS)} 之一")
    secret_env_raw = notifier_raw.get("secret_env", "FEISHU_SECRET")
    if secret_env_raw is not None and not isinstance(secret_env_raw, str):
        raise ConfigError("notifier.secret_env 必须是字符串或省略")
    notifier = NotifierConfig(
        kind=kind,
        webhook_url_env=_str(notifier_raw, "webhook_url_env", "FEISHU_WEBHOOK_URL", "notifier"),
        secret_env=secret_env_raw.strip() if secret_env_raw else None,
        max_chars=_int(notifier_raw, "max_chars", 1800, 100, "notifier"),
        retry=_int(notifier_raw, "retry", 3, 1, "notifier"),
        timeout_seconds=_int(notifier_raw, "timeout_seconds", 15, 1, "notifier"),
    )

    plugins_raw = data.get("plugin", [])
    if not isinstance(plugins_raw, list) or not plugins_raw:
        raise ConfigError("至少需要一个 [[plugin]] 配置")
    plugins: list[PluginConfig] = []
    seen: set[str] = set()
    for index, entry in enumerate(plugins_raw):
        where = f"plugin[{index}]"
        if not isinstance(entry, dict):
            raise ConfigError(f"{where} 必须是表")
        name = _str(entry, "name", "", where)
        if name in seen:
            raise ConfigError(f"{where}.name 重复：{name}")
        seen.add(name)
        command_raw = entry.get("command")
        if not isinstance(command_raw, list) or not command_raw or not all(
            isinstance(item, str) and item for item in command_raw
        ):
            raise ConfigError(f"{where}.command 必须是非空字符串数组")
        notify = _str(entry, "notify", "always", where)
        if notify not in NOTIFY_MODES:
            raise ConfigError(f"{where}.notify 必须是 {'、'.join(NOTIFY_MODES)} 之一")
        passthrough_raw = entry.get("env_passthrough", [])
        if not isinstance(passthrough_raw, list) or not all(
            isinstance(item, str) and item for item in passthrough_raw
        ):
            raise ConfigError(f"{where}.env_passthrough 必须是字符串数组")
        options_raw = entry.get("options", {})
        if not isinstance(options_raw, dict):
            raise ConfigError(f"{where}.options 必须是表")
        cwd_raw = entry.get("cwd", ".")
        if not isinstance(cwd_raw, str) or not cwd_raw.strip():
            raise ConfigError(f"{where}.cwd 必须是非空字符串")
        cwd = Path(cwd_raw)
        if not cwd.is_absolute():
            cwd = base_dir / cwd
        plugins.append(
            PluginConfig(
                name=name,
                command=tuple(command_raw),
                interval_seconds=_int(entry, "interval_seconds", 3600, 1, where),
                timeout_seconds=_int(entry, "timeout_seconds", 60, 1, where),
                notify=notify,
                enabled=_bool(entry, "enabled", True, where),
                cooldown_seconds=_int(entry, "cooldown_seconds", 0, 0, where),
                notify_recovery=_bool(entry, "notify_recovery", True, where),
                env_passthrough=tuple(passthrough_raw),
                options=dict(options_raw),
                cwd=cwd,
            )
        )

    if service.env_file is not None:
        load_env_file(service.env_file)

    return Config(
        path=path,
        base_dir=base_dir,
        service=service,
        notifier=notifier,
        plugins=tuple(plugins),
    )