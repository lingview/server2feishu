#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import sqlite3
import sys
from pathlib import Path

TOTAL_TARGET = 10733373
TARGETS = {
    "cpan": 50133,
    "npm": 4592818,
    "go": 2829569,
    "maven": 486320,
    "pypi": 851293,
    "nuget": 851328,
    "cargo": 322168,
    "packagist": 361659,
    "rubygems": 200942,
    "cocoapods": 102338,
    "small": 74148,
    "swift": 10307,
}
ORDER = ("cpan", "npm", "go", "maven", "pypi", "nuget", "cargo", "packagist", "rubygems", "cocoapods", "small", "swift")


def load_request() -> dict:
    try:
        data = json.load(sys.stdin)
    except ValueError as exc:
        raise SystemExit(f"请求不是合法 JSON：{exc}")
    if not isinstance(data, dict) or data.get("schema") != "server2feishu.request/v1":
        raise SystemExit("请求 schema 不匹配")
    return data


def read_counts(path: Path, ecosystem: str | None = None) -> dict[str, int] | None:
    if not path.is_file():
        return None
    try:
        conn = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True, timeout=10)
    except sqlite3.Error:
        return None
    try:
        if ecosystem:
            rows = dict(conn.execute("select status, count(*) from record where ecosystem=? group by status", (ecosystem,)))
        else:
            rows = dict(conn.execute("select status, count(*) from record group by status"))
    except sqlite3.Error:
        return None
    finally:
        conn.close()
    return rows


def read_pids(path: Path) -> dict[str, int]:
    pids: dict[str, int] = {}
    if not path.is_file():
        return pids
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].isdigit():
            pids[parts[0]] = int(parts[1])
    return pids


def alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(0x1000, False, pid)
        if not handle:
            return False
        kernel32.CloseHandle(handle)
        return True
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def discover(root: Path) -> list[tuple[str, Path]]:
    shards: list[tuple[str, Path]] = [("cpan", root / "_sca_enrich" / "k3-full-20261128" / "enrich.sqlite")]
    found: dict[str, Path] = {}
    for path in root.glob("_sca_enrich/k3-shard-*/enrich.sqlite"):
        found[path.parent.name.replace("k3-shard-", "")] = path
    for name in ORDER:
        if name == "cpan":
            continue
        if name in found:
            shards.append((name, found.pop(name)))
    for name in sorted(found):
        shards.append((name, found[name]))
    return shards


def build_report(request: dict) -> dict:
    options = request.get("options") or {}
    root = Path(options.get("root") or "/root/qiufeng-enrich")
    total_target = int(options.get("total_target") or TOTAL_TARGET)
    targets = dict(TARGETS)
    targets.update(options.get("targets") or {})
    pid_file = root / "_sca_enrich" / "k3-shards" / "pids.txt"
    pids = read_pids(pid_file)

    rows: list[tuple[str, int]] = []
    total_all = 0
    missing: list[str] = []
    for name, path in discover(root):
        counts = read_counts(path, "cpan" if name == "cpan" else None)
        if counts is None:
            missing.append(name)
            value = 0
        else:
            value = sum(counts.values())
        raw = counts if name != "cpan" else read_counts(path)
        total_all += sum(raw.values()) if raw else value
        rows.append((name, value))

    problems: list[str] = []
    lines = [f"总进度： {total_all / total_target * 100:.1f}%", ""]
    for name, value in rows:
        target = int(targets.get(name, 0))
        pct = (value / target * 100) if target else 0.0
        suffix = ""
        if name in missing:
            suffix = "（无数据）"
        elif target and pct < 100 and name in pids and not alive(pids[name]):
            suffix = "（未运行）"
            problems.append(name)
        lines.append(f"{name}富化进度： {pct:.0f}%{suffix}")

    if problems:
        lines += ["", "注意：" + "、".join(problems) + " 进程未运行"]
    elif not pid_file.is_file():
        lines += ["", "未找到进程清单，无法判断进程存活"]

    status = "warn" if problems or missing or not pid_file.is_file() else "ok"
    return {
        "schema": "server2feishu.report/v1",
        "plugin": request.get("plugin", "k3_progress"),
        "status": status,
        "title": "秋风代码 K3 富化进度",
        "lines": lines,
        "metrics": {"total": total_all, "target": total_target, "missing": ",".join(missing)},
        "fingerprint": f"k3:{total_all}:{','.join(problems)}:{','.join(missing)}",
        "notify": "inherit",
        "cooldown_seconds": 0,
    }


def main() -> int:
    report = build_report(load_request())
    sys.stdout.buffer.write(json.dumps(report, ensure_ascii=False).encode("utf-8") + b"\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())