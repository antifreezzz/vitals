"""Identify — превращаем безликий процесс (chrome/«file:// Content»/«2.1.161»)
в ярлык.

format_label — чистая функция (тестируема). label_for — тонкая обёртка,
читающая /proc/<pid>/cmdline, exe и родителя.
"""
from __future__ import annotations

import os
import re

# каталоги, не несущие имени приложения — пропускаем при выводе аппа из пути
_GENERIC_DIRS = {
    "versions", "version", "bin", "sbin", "dist", "build", "current", "app",
    "lib", "libexec", "share", "local", ".local", "opt", "usr", "home", "users",
    "node_modules", "release", "releases", "x64", "x86_64-linux-gnu", "target",
}
# каталоги, дети которых — имена пользователей, а не приложений
_HOME_DIRS = {"home", "users"}
# имя-«версия» с хотя бы одним разделителем: 2.1.161, v3.0.0, 1.2-3
# (одиночные токены вроде v8/161 НЕ считаем версией, чтобы не путать с именем)
_VERSION_RE = re.compile(r"v?\d+([.\-]\d+)+")


def _looks_uninformative(name: str) -> bool:
    """True, если имя процесса ничего не говорит (номер версии)."""
    return bool(_VERSION_RE.fullmatch(name))


def _app_from_path(path: str) -> str | None:
    """Вытащить имя приложения из пути к exe: .../claude/versions/2.1.161 -> claude."""
    parts = [p for p in path.split("/") if p][:-1]  # без самого basename
    for i in range(len(parts) - 1, -1, -1):
        seg = parts[i]
        if seg.lower() in _GENERIC_DIRS:
            continue
        if _looks_uninformative(seg):
            continue
        if i > 0 and parts[i - 1].lower() in _HOME_DIRS:
            continue  # это имя пользователя (.../home/<user>/...), не приложение
        return seg
    return None


def _url_hint(cmdline: list[str]) -> str | None:
    for tok in cmdline:
        if tok.startswith(("file://", "http://", "https://")):
            # укоротить до «хвоста» пути, чтобы влезало в нотификацию
            tail = tok.split("://", 1)[-1]
            return "/".join(tail.rstrip("/").split("/")[-2:]) or tail
        if tok.endswith((".html", ".htm")):
            return "/".join(tok.rstrip("/").split("/")[-2:])
    return None


def format_label(name: str, cmdline: list[str], parent_name: str | None,
                 exe: str | None = None) -> str:
    """Человекочитаемый ярлык процесса."""
    if not cmdline and not exe:
        return name

    # дочерний процесс chromium/electron виден по --type=renderer|gpu|utility|…
    ctype = None
    for tok in cmdline:
        if tok.startswith("--type="):
            ctype = tok[len("--type="):]
            break
    if ctype:
        head = parent_name or name
        hint = _url_hint(cmdline)
        return f"{head} → {ctype}" + (f" ({hint})" if hint else "")

    # безликое имя-версия (напр. «2.1.161») -> апп из пути exe: «claude (2.1.161)»
    if _looks_uninformative(name):
        path = exe or (cmdline[0] if cmdline else "")
        app = _app_from_path(path)
        if app and app.lower() != name.lower():
            return f"{app} ({name})"

    return name


def label_for(pid: int, name: str) -> str:
    """Ярлык по живому pid: читает cmdline, exe и имя родителя из /proc."""
    cmdline: list[str] = []
    parent_name: str | None = None
    exe: str | None = None
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            cmdline = [c.decode("utf-8", "replace")
                       for c in f.read().split(b"\x00") if c]
    except OSError:
        return name
    try:
        exe = os.readlink(f"/proc/{pid}/exe")
    except OSError:
        exe = None
    try:
        with open(f"/proc/{pid}/stat") as f:
            ppid = int(f.read().split(") ", 1)[1].split()[1])
        with open(f"/proc/{ppid}/comm") as f:
            parent_name = f.read().strip()
    except (OSError, IndexError, ValueError):
        parent_name = None
    return format_label(name, cmdline, parent_name, exe=exe)
