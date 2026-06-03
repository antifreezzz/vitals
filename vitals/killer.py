"""Killer — чистая логика выбора жертвы + стейтфул AutoKiller.

Отделено от GTK, чтобы юнит-тестить как evaluator.
choose_victim — чистая функция. AutoKiller держит удержание PSI и cooldown.
"""
from __future__ import annotations

import math
import os
import time

from .config import Config, GB


def choose_victim(candidates, growth: dict, cfg: Config, exclude_pids=()):
    """Самый «раскачивающий лодку» среди разрешённых, либо None.

    Разрешён процесс: мой, не в protect_names, не self, RSS ≥ kill_min_rss_gb,
    рост за окно ≥ kill_min_growth_gb. Выбираем максимальный рост.
    """
    protect = set(cfg.protect_names)
    floor_rss = cfg.kill_min_rss_gb * GB
    floor_growth = cfg.kill_min_growth_gb * GB
    best = None
    best_g = 0
    for p in candidates:
        if not p.mine or p.pid in exclude_pids:
            continue
        if p.name in protect:
            continue
        if p.rss < floor_rss:
            continue
        g = growth.get(p.pid, 0)
        if g < floor_growth:
            continue
        if best is None or g > best_g or (g == best_g and p.rss > best.rss):
            best, best_g = p, g
    return best


class AutoKiller:
    """Решает, когда и кого авто-killить. Кулдаун и удержание PSI внутри."""

    def __init__(self, cfg: Config):
        self.cfg = cfg
        self._hold = 0
        self._cooldown_until = 0.0
        self._pid = os.getpid()
        self._clock = time.monotonic

    def _need(self) -> int:
        return max(1, math.ceil(self.cfg.psi_kill_secs / max(1, self.cfg.sample_interval)))

    def decide(self, m: dict, now: float | None = None):
        """Вернуть жертву (ProcInfo) для реза или None."""
        if not self.cfg.auto_kill:
            self._hold = 0
            return None
        now = self._clock() if now is None else now
        if now < self._cooldown_until:
            return None
        psi = m.get("mem_psi_full10")
        if psi is None or psi < self.cfg.psi_kill_pct:
            self._hold = 0
            return None
        self._hold = min(self._hold + 1, self._need())
        if self._hold < self._need():
            return None
        victim = choose_victim(
            m.get("tracked", []), m.get("growth", {}), self.cfg, {self._pid}
        )
        if victim is None:
            return None  # держим hold — стрельнём, как появится виновник
        self._hold = 0
        self._cooldown_until = now + self.cfg.kill_cooldown_secs
        return victim
