from __future__ import annotations

from datetime import datetime

from .protocol import Report

TRUNCATE_SUFFIX = "\n…（已截断）"


def render_text(report: Report, fired_at: datetime, max_chars: int) -> str:
    header = f"{report.title} {fired_at:%Y-%m-%d %H:%M:%S}"
    text = header if not report.lines else header + "\n" + "\n".join(report.lines)
    if len(text) <= max_chars:
        return text
    keep = max_chars - len(TRUNCATE_SUFFIX)
    if keep <= 0:
        return TRUNCATE_SUFFIX.lstrip("\n")[:max_chars]
    return text[:keep] + TRUNCATE_SUFFIX