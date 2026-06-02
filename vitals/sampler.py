"""Sampler — сырые метрики RAM/swap/load и список процессов по RSS."""
from __future__ import annotations

import getpass
import os
import time
from dataclasses import dataclass

import psutil

from .config import Config, GB, MB
from .tracker import ProcessTracker


@dataclass
class ProcInfo:
    pid: int
    name: str
    rss: int
    mine: bool  # принадлежит текущему юзеру (можно убивать)


class Sampler:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.me = getpass.getuser()
        self.total = psutil.virtual_memory().total
        self.ncpu = psutil.cpu_count() or 1
        self._prev_sout = psutil.swap_memory().sout
        self._prev_t = time.monotonic()

    def top_processes(self) -> list[ProcInfo]:
        procs = []
        for p in psutil.process_iter(["pid", "name", "memory_info", "username"]):
            try:
                mi = p.info["memory_info"]
                if mi is None:
                    continue
                procs.append(ProcInfo(
                    pid=p.info["pid"],
                    name=p.info["name"] or "?",
                    rss=mi.rss,
                    mine=(p.info["username"] == self.me),
                ))
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        procs.sort(key=lambda x: x.rss, reverse=True)
        return procs

    def swap_out_rate_mb_s(self) -> float:
        now = time.monotonic()
        sout = psutil.swap_memory().sout
        dt = max(now - self._prev_t, 1e-3)
        rate = (sout - self._prev_sout) / dt / MB
        self._prev_sout = sout
        self._prev_t = now
        return max(rate, 0.0)

    def sample(self, tracker: ProcessTracker) -> dict:
        vm = psutil.virtual_memory()
        procs = self.top_processes()
        spikes = tracker.update(procs[: self.cfg.track_n])
        biggest = procs[0] if procs else None
        return {
            "mem_avail_pct": vm.available / self.total * 100,
            "mem_avail_gb": vm.available / GB,
            "swap_out_rate": self.swap_out_rate_mb_s(),
            "load1": os.getloadavg()[0],
            "ncpu": self.ncpu,
            "spikes": spikes,
            "biggest_name": biggest.name if biggest else "?",
            "biggest_pct": (biggest.rss / self.total * 100) if biggest else 0.0,
            "top": procs[: self.cfg.top_n],
        }
