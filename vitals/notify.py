"""Обёртки: notify-send и журнал событий."""
from __future__ import annotations

import os
import subprocess
import time

from .config import LOG_PATH, MB

_LOG_CAP = 2 * MB


def notify(title: str, body: str, urgent: bool = False) -> None:
    try:
        subprocess.Popen([
            "notify-send", "-a", "vitals",
            "-u", "critical" if urgent else "normal",
            title, body,
        ])
    except FileNotFoundError:
        pass


def log_event(line: str) -> None:
    try:
        if os.path.exists(LOG_PATH) and os.path.getsize(LOG_PATH) > _LOG_CAP:
            os.replace(LOG_PATH, LOG_PATH + ".1")
        ts = time.strftime("%Y-%m-%d %H:%M:%S")
        with open(LOG_PATH, "a") as f:
            f.write(f"{ts}  {line}\n")
    except OSError:
        pass
