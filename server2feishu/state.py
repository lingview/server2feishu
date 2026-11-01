from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class PluginState:
    plugin: str
    last_run_at: str | None
    last_status: str | None
    last_fingerprint: str | None
    last_push_at: str | None
    last_push_ok: int | None
    consecutive_failures: int


class StateStore:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(path, timeout=10)
        self.conn.execute("PRAGMA journal_mode=WAL")
        self._init()

    def _init(self) -> None:
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS plugin_state (
                plugin TEXT PRIMARY KEY,
                last_run_at TEXT,
                last_status TEXT,
                last_fingerprint TEXT,
                last_push_at TEXT,
                last_push_ok INTEGER,
                consecutive_failures INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS plugin_run (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                plugin TEXT NOT NULL,
                run_id TEXT NOT NULL,
                fired_at TEXT NOT NULL,
                outcome TEXT NOT NULL,
                status TEXT,
                fingerprint TEXT,
                exit_code INTEGER,
                duration_ms INTEGER,
                error TEXT
            );
            CREATE TABLE IF NOT EXISTS push_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                plugin TEXT NOT NULL,
                run_id TEXT,
                sent_at TEXT NOT NULL,
                transport TEXT NOT NULL,
                ok INTEGER NOT NULL,
                http_code INTEGER,
                response_head TEXT,
                reason TEXT
            );
            """
        )
        self.conn.commit()

    def get(self, plugin: str) -> PluginState | None:
        row = self.conn.execute(
            "SELECT plugin, last_run_at, last_status, last_fingerprint, last_push_at, last_push_ok, consecutive_failures FROM plugin_state WHERE plugin = ?",
            (plugin,),
        ).fetchone()
        if row is None:
            return None
        return PluginState(*row)

    def mark(
        self,
        plugin: str,
        last_run_at: str,
        last_status: str,
        fingerprint: str | None = None,
        push_at: str | None = None,
        push_ok: int | None = None,
        failures_delta: int = 0,
        reset_failures: bool = False,
    ) -> None:
        row = self.get(plugin)
        next_fingerprint = fingerprint if fingerprint is not None else (row.last_fingerprint if row else None)
        next_push_at = push_at if push_at is not None else (row.last_push_at if row else None)
        next_push_ok = push_ok if push_ok is not None else (row.last_push_ok if row else None)
        if reset_failures:
            failures = 0
        else:
            failures = (row.consecutive_failures if row else 0) + failures_delta
        self.conn.execute(
            """
            INSERT INTO plugin_state(plugin, last_run_at, last_status, last_fingerprint, last_push_at, last_push_ok, consecutive_failures)
            VALUES(?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(plugin) DO UPDATE SET
                last_run_at = excluded.last_run_at,
                last_status = excluded.last_status,
                last_fingerprint = excluded.last_fingerprint,
                last_push_at = excluded.last_push_at,
                last_push_ok = excluded.last_push_ok,
                consecutive_failures = excluded.consecutive_failures
            """,
            (plugin, last_run_at, last_status, next_fingerprint, next_push_at, next_push_ok, failures),
        )
        self.conn.commit()

    def record_run(
        self,
        plugin: str,
        run_id: str,
        fired_at: str,
        outcome: str,
        status: str | None = None,
        fingerprint: str | None = None,
        exit_code: int | None = None,
        duration_ms: int | None = None,
        error: str | None = None,
    ) -> None:
        self.conn.execute(
            "INSERT INTO plugin_run(plugin, run_id, fired_at, outcome, status, fingerprint, exit_code, duration_ms, error) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (plugin, run_id, fired_at, outcome, status, fingerprint, exit_code, duration_ms, error),
        )
        self.conn.commit()

    def record_push(
        self,
        plugin: str,
        run_id: str | None,
        sent_at: str,
        transport: str,
        ok: bool,
        http_code: int | None = None,
        response_head: str | None = None,
        reason: str | None = None,
    ) -> None:
        self.conn.execute(
            "INSERT INTO push_log(plugin, run_id, sent_at, transport, ok, http_code, response_head, reason) VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
            (plugin, run_id, sent_at, transport, 1 if ok else 0, http_code, response_head, reason),
        )
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()