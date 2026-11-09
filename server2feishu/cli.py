from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import datetime
from pathlib import Path

from .config import ConfigError, load_config
from .engine import execute
from .notifiers import NotifierError, create_notifier
from .scheduler import Service
from .state import StateStore


def _setup_logging(level: str, log_file: Path | None) -> None:
    handlers: list[logging.Handler] = [logging.StreamHandler(sys.stderr)]
    if log_file is not None:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.FileHandler(log_file, encoding="utf-8"))
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        handlers=handlers,
        force=True,
    )


def cmd_validate(args: argparse.Namespace) -> int:
    cfg = load_config(Path(args.config))
    print(f"配置有效：{cfg.path}")
    print(f"通知类型：{cfg.notifier.kind}，消息上限 {cfg.notifier.max_chars} 字符")
    for plugin in cfg.plugins:
        state = "启用" if plugin.enabled else "停用"
        print(f"- {plugin.name}（{state}，每 {plugin.interval_seconds}s，通知策略 {plugin.notify}）")
    return 0


def cmd_run_once(args: argparse.Namespace) -> int:
    cfg = load_config(Path(args.config))
    plugin = next((item for item in cfg.plugins if item.name == args.plugin), None)
    if plugin is None:
        print(f"未找到插件：{args.plugin}", file=sys.stderr)
        return 2
    _setup_logging(cfg.service.log_level, None if args.dry_run else cfg.service.state_dir / "service.log")
    store = None if args.dry_run else StateStore(cfg.service.state_dir / "state.db")
    notifier = None
    if not args.dry_run:
        notifier = create_notifier(cfg.notifier)
    fired_at = datetime.now().astimezone()
    try:
        result = execute(
            cfg,
            plugin,
            store,
            fired_at,
            notifier=notifier,
            force=args.force,
            dry_run=args.dry_run,
        )
    finally:
        if store is not None:
            store.close()
    if args.json:
        print(
            json.dumps(
                {
                    "plugin": result.plugin,
                    "outcome": result.outcome,
                    "status": result.status,
                    "sent": result.sent,
                    "reason": result.reason,
                    "detail": result.detail,
                    "text": result.text,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        mode = "dry-run" if args.dry_run else ("已推送" if result.sent else "未推送")
        print(f"插件：{result.plugin}")
        print(f"结果：{result.outcome}，状态：{result.status}，{mode}（{result.reason}）")
        if result.detail:
            print(f"说明：{result.detail}")
        if result.text:
            print("---")
            print(result.text)
    return 0 if result.outcome == "ok" else 1


def cmd_test_push(args: argparse.Namespace) -> int:
    cfg = load_config(Path(args.config))
    _setup_logging(cfg.service.log_level, None)
    message = f"server2feishu 测试消息 {datetime.now():%Y-%m-%d %H:%M:%S}"
    if args.dry_run:
        print(f"[dry-run] 将向 {cfg.notifier.kind} 发送：{message}")
        return 0
    notifier = create_notifier(cfg.notifier)
    push = notifier.send(message)
    print(f"推送结果：{'成功' if push.ok else '失败'}，HTTP {push.http_code}，响应：{push.head[:200]}")
    return 0 if push.ok else 1


def cmd_serve(args: argparse.Namespace) -> int:
    cfg = load_config(Path(args.config))
    _setup_logging(cfg.service.log_level, cfg.service.state_dir / "service.log")
    Service(cfg).run_forever()
    return 0


def _add_config(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--config", default="config.toml", help="配置文件路径")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="server2feishu")
    sub = parser.add_subparsers(dest="command", required=True)
    validate = sub.add_parser("validate", help="校验配置")
    _add_config(validate)
    run_once = sub.add_parser("run-once", help="立即执行一次指定插件")
    _add_config(run_once)
    run_once.add_argument("--plugin", required=True)
    run_once.add_argument("--dry-run", action="store_true")
    run_once.add_argument("--force", action="store_true")
    run_once.add_argument("--json", action="store_true")
    serve = sub.add_parser("serve", help="长驻运行")
    _add_config(serve)
    test_push = sub.add_parser("test-push", help="发送一条测试消息")
    _add_config(test_push)
    test_push.add_argument("--dry-run", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "validate":
            return cmd_validate(args)
        if args.command == "run-once":
            return cmd_run_once(args)
        if args.command == "test-push":
            return cmd_test_push(args)
        if args.command == "serve":
            return cmd_serve(args)
    except ConfigError as exc:
        print(f"配置错误：{exc}", file=sys.stderr)
        return 2
    except NotifierError as exc:
        print(f"通知器初始化失败：{exc}", file=sys.stderr)
        return 2
    except RuntimeError as exc:
        print(f"启动失败：{exc}", file=sys.stderr)
        return 3
    return 2