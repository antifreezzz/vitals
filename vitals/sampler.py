"""Sampler — сырые метрики RAM/swap/load и список процессов по RSS."""
from __future__ import annotations

import getpass
import os
import time
from dataclasses import dataclass

import psutil

from .config import Config, GB, MB
from .identify import label_for
from .tracker import ProcessTracker


def parse_pressure(text: str) -> dict:
    """{'some_avg10': float, 'full_avg10': float} из /proc/pressure/memory.

    Пустой dict, если строки не распознаны (старое ядро/нет PSI).
    """
    out: dict = {}
    for line in text.splitlines():
        parts = line.split()
        if not parts or parts[0] not in ("some", "full"):
            continue
        for tok in parts[1:]:
            if tok.startswith("avg10="):
                try:
                    out[f"{parts[0]}_avg10"] = float(tok[len("avg10="):])
                except ValueError:
                    pass
    return out


def read_psi(path: str = "/proc/pressure/memory") -> dict:
    """PSI-метрики памяти или пустой dict, если файла нет."""
    try:
        with open(path) as f:
            return parse_pressure(f.read())
    except OSError:
        return {}


def hottest_sensor(temps: dict, chips=()) -> tuple[float, str] | None:
    """Самый горячий сенсор из структуры psutil.sensors_temperatures().

    temps: {chip: [shwtemp(label, current, high, critical), ...]}.
    chips: фильтр имён чипов (пусто = все). None если нет валидных показаний.
    Возвращает (°C, "chip/label").
    """
    best_c: float | None = None
    best_label = ""
    for chip, entries in temps.items():
        if chips and chip not in chips:
            continue
        for e in entries:
            cur = getattr(e, "current", None)
            if cur is None:
                continue
            if best_c is None or cur > best_c:
                best_c = cur
                lbl = getattr(e, "label", "") or ""
                best_label = f"{chip}/{lbl}" if lbl else chip
    if best_c is None:
        return None
    return best_c, best_label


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

    def disk_free(self) -> tuple[float | None, float | None]:
        """(free_pct, free_gb) для cfg.disk_path или (None, None) при ошибке."""
        if not self.cfg.monitor_disk:
            return None, None
        try:
            du = psutil.disk_usage(self.cfg.disk_path)
        except OSError:
            return None, None
        free_pct = du.free / du.total * 100 if du.total else 0.0
        return free_pct, du.free / GB

    def temperature(self) -> tuple[float | None, str | None]:
        """(°C, label) самого горячего сенсора или (None, None)."""
        if not self.cfg.monitor_temp:
            return None, None
        fn = getattr(psutil, "sensors_temperatures", None)
        if fn is None:
            return None, None
        try:
            temps = fn()
        except (OSError, RuntimeError):
            return None, None
        hot = hottest_sensor(temps or {}, self.cfg.temp_chips)
        if hot is None:
            return None, None
        return hot

    def sample(self, tracker: ProcessTracker) -> dict:
        vm = psutil.virtual_memory()
        psi = read_psi()
        procs = self.top_processes()
        spikes = tracker.update(procs[: self.cfg.track_n])
        # спайки редки — навешиваем человекочитаемый ярлык на каждый виновника
        for sp in spikes:
            sp["name"] = label_for(sp["pid"], sp["name"])
        biggest = procs[0] if procs else None
        biggest_pct = (biggest.rss / self.total * 100) if biggest else 0.0
        biggest_name = biggest.name if biggest else "?"
        # ярлык «прожоры» резолвим только когда она реально жрёт (порог red) —
        # чтобы не дёргать /proc каждый тик на холостом ходу
        if biggest and biggest_pct >= self.cfg.biggest_proc_pct:
            biggest_name = label_for(biggest.pid, biggest.name)
        disk_free_pct, disk_free_gb = self.disk_free()
        temp_max_c, temp_label = self.temperature()
        return {
            "mem_avail_pct": vm.available / self.total * 100,
            "mem_avail_gb": vm.available / GB,
            "swap_out_rate": self.swap_out_rate_mb_s(),
            "mem_psi_full10": psi.get("full_avg10"),
            "mem_psi_some10": psi.get("some_avg10"),
            "load1": os.getloadavg()[0],
            "ncpu": self.ncpu,
            "disk_free_pct": disk_free_pct,
            "disk_free_gb": disk_free_gb,
            "temp_max_c": temp_max_c,
            "temp_label": temp_label,
            "spikes": spikes,
            "biggest_name": biggest_name,
            "biggest_pct": biggest_pct,
            "top": procs[: self.cfg.top_n],
            "tracked": procs[: self.cfg.track_n],
            "growth": tracker.growth_by_pid(),
        }
