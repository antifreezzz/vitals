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


def build_send_args(title: str, body: str, urgent: bool, replace_id=None) -> list:
    """Аргументы notify-send для удерживаемой всплывашки (-p печатает id)."""
    args = ["notify-send", "-a", "vitals",
            "-u", "critical" if urgent else "normal", "-p"]
    if replace_id is not None:
        args += ["-r", str(replace_id)]
    args += [title, body]
    return args


class Notifier:
    """Одна удерживаемая всплывашка: update() обновляет на месте, close() гасит.

    Бэкенды по убыванию приоритета: gi Notify -> notify-send -r -> stateless.
    """

    def __init__(self, app_name: str = "vitals"):
        self._notif = None
        self._send_id = None
        self._Notify = None
        self._backend = "send"
        try:
            import gi
            gi.require_version("Notify", "0.7")
            from gi.repository import Notify
            Notify.init(app_name)
            self._Notify = Notify
            self._backend = "gi"
        except Exception:
            self._backend = "send"

    def update(self, title: str, body: str, urgent: bool = False) -> None:
        if self._backend == "gi":
            self._update_gi(title, body, urgent)
        else:
            self._update_send(title, body, urgent)

    def _update_gi(self, title, body, urgent) -> None:
        N = self._Notify
        try:
            if self._notif is None:
                self._notif = N.Notification.new(title, body, None)
            else:
                self._notif.update(title, body, None)
            self._notif.set_urgency(
                N.Urgency.CRITICAL if urgent else N.Urgency.NORMAL
            )
            self._notif.show()
        except Exception:
            pass

    def _update_send(self, title, body, urgent) -> None:
        import subprocess
        try:
            out = subprocess.run(
                build_send_args(title, body, urgent, self._send_id),
                capture_output=True, text=True, timeout=2,
            )
            sid = out.stdout.strip()
            if sid.isdigit():
                self._send_id = int(sid)
        except (FileNotFoundError, subprocess.TimeoutExpired):
            pass

    def close(self) -> None:
        if self._backend == "gi" and self._notif is not None:
            try:
                self._notif.close()
            except Exception:
                pass
            self._notif = None
        self._send_id = None
