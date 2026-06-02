"""Детект полноэкранного активного окна через xprop (X11)."""
from __future__ import annotations

import subprocess


def _xprop(*args: str) -> str:
    try:
        out = subprocess.run(
            ["xprop", *args],
            capture_output=True, text=True, timeout=1,
        )
        return out.stdout
    except (FileNotFoundError, subprocess.SubprocessError):
        return ""


def is_fullscreen() -> bool:
    """True, если активное окно в состоянии _NET_WM_STATE_FULLSCREEN."""
    root = _xprop("-root", "_NET_ACTIVE_WINDOW")
    # формат: _NET_ACTIVE_WINDOW(WINDOW): window id # 0x3a00007
    if "0x" not in root:
        return False
    wid = root.split("#", 1)[-1].strip().split()[0] if "#" in root else root.strip().split()[-1]
    if not wid.startswith("0x"):
        return False
    state = _xprop("-id", wid, "_NET_WM_STATE")
    return "_NET_WM_STATE_FULLSCREEN" in state
