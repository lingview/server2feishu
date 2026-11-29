from __future__ import annotations

from dataclasses import dataclass


class NotifierError(Exception):
    pass


@dataclass(frozen=True)
class PushResult:
    ok: bool
    http_code: int | None
    head: str
    error: str | None = None


class Notifier:
    name = "base"

    def send(self, text: str) -> PushResult:
        raise NotImplementedError