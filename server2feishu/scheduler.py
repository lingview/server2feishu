from __future__ import annotations

import logging
import os
import signal
import threading
from datetime import datetime
from pathlib import Path

from .config import Config
from .engine import execute
from .notifiers import create_notifier
from .state import StateStore


class InstanceLock:
    def __init__(self, path: Path):
        self.path = path
        self.fd: int | None = None

    def acquire(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o644)
        os.ftruncate(fd, 0)
        os.write(fd, f"{os.getpid()}\n".encode())
        os.lseek(fd, 0, os.SEEK_SET)
        try:
            if os.name == "posix":
                import fcntl

                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            else:
                import msvcrt

                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            os.close(fd)
            raise RuntimeError(f"已有实例在运行：{self.path}") from exc
        self.fd = fd

    def release(self) -> None:
        if self.fd is None:
            return
        try:
            if os.name == "posix":
                import fcntl

                fcntl.flock(self.fd, fcntl.LOCK_UN)
            else:
                import msvcrt

                os.lseek(self.fd, 0, os.SEEK_SET)
                msvcrt.locking(self.fd, msvcrt.LK_UNLCK, 1)
        finally:
            os.close(self.fd)
            self.fd = None
            try:
                self.path.unlink()
            except FileNotFoundError:
                pass


class Service:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.store = StateStore(cfg.service.state_dir / "state.db")
        self.notifier = None
        self.logger = logging.getLogger("server2feishu")
        self.stop = threading.Event()

    def request_stop(self, signum=None, frame=None) -> None:
        self.logger.info("收到退出信号 %s", signum)
        self.stop.set()

    def run_forever(self) -> None:
        lock = InstanceLock(self.cfg.service.state_dir / "service.lock")
        lock.acquire()
        try:
            self.notifier = create_notifier(self.cfg.notifier)
            signal.signal(signal.SIGTERM, self.request_stop)
            signal.signal(signal.SIGINT, self.request_stop)
            self.logger.info("服务启动，插件 %d 个，tick %s 秒", len(self.cfg.plugins), self.cfg.service.tick_seconds)
            while not self.stop.is_set():
                self.run_due()
                self.stop.wait(self.cfg.service.tick_seconds)
            self.logger.info("服务停止")
        finally:
            self.store.close()
            lock.release()

    def run_due(self) -> None:
        now = datetime.now().astimezone()
        for plugin in self.cfg.plugins:
            if not plugin.enabled or self.stop.is_set():
                continue
            prev = self.store.get(plugin.name)
            if prev is not None and prev.last_run_at:
                elapsed = (now - datetime.fromisoformat(prev.last_run_at)).total_seconds()
                if elapsed < plugin.interval_seconds:
                    continue
            fired_at = datetime.now().astimezone()
            try:
                result = execute(self.cfg, plugin, self.store, fired_at, notifier=self.notifier)
            except Exception:
                self.logger.exception("插件 %s 执行异常", plugin.name)
                continue
            self.logger.info(
                "插件 %s 完成：%s 状态=%s 推送=%s（%s）",
                plugin.name,
                result.outcome,
                result.status,
                result.sent,
                result.reason,
            )