"""Identify — превращаем безликий процесс (chrome/«file:// Content») в ярлык.

format_label — чистая функция (тестируема). label_for — тонкая обёртка,
читающая /proc/<pid>/cmdline и родителя.
"""
from __future__ import annotations

import os

_CHROMISH = ("chrome", "chromium", "electron", "msedge", "brave", "opera")


def _url_hint(cmdline: list[str]) -> str | None:
    for tok in cmdline:
        if tok.startswith(("file://", "http://", "https://")):
            # укоротить до «хвоста» пути, чтобы влезало в нотификацию
            tail = tok.split("://", 1)[-1]
            return "/".join(tail.rstrip("/").split("/")[-2:]) or tail
        if tok.endswith((".html", ".htm")):
            return "/".join(tok.rstrip("/").split("/")[-2:])
    return None


def format_label(name: str, cmdline: list[str], parent_name: str | None) -> str:
    """Человекочитаемый ярлык процесса."""
    if not cmdline:
        return name

    ctype = None
    for tok in cmdline:
        if tok.startswith("--type="):
            ctype = tok[len("--type="):]
            break

    is_chromish = any(c in name.lower() for c in _CHROMISH) or ctype is not None
    if is_chromish:
        head = parent_name or name
        kind = ctype or "process"
        hint = _url_hint(cmdline)
        return f"{head} → {kind}" + (f" ({hint})" if hint else "")

    return name


def label_for(pid: int, name: str) -> str:
    """Ярлык по живому pid: читает cmdline и имя родителя из /proc."""
    cmdline: list[str] = []
    parent_name: str | None = None
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            cmdline = [c.decode("utf-8", "replace")
                       for c in f.read().split(b"\x00") if c]
    except OSError:
        return name
    try:
        with open(f"/proc/{pid}/stat") as f:
            ppid = int(f.read().split(") ", 1)[1].split()[1])
        with open(f"/proc/{ppid}/comm") as f:
            parent_name = f.read().strip()
    except (OSError, IndexError, ValueError):
        parent_name = None
    return format_label(name, cmdline, parent_name)
