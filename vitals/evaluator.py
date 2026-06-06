"""Evaluator — чистая функция: метрики + прошлое состояние -> (state, reasons).

Без сторонних зависимостей и GTK, чтобы юнит-тестить изолированно.
"""
from __future__ import annotations

from .config import Config

LEVELS = ["green", "yellow", "red"]


def free_zone(pct: float, yellow: float, red: float) -> str:
    """Зона для метрики «свободно%»: ниже = хуже. Порог не считается выходом."""
    if pct < red:
        return "red"
    if pct < yellow:
        return "yellow"
    return "green"


def high_zone(val: float, yellow: float, red: float) -> str:
    """Зона для метрики, где выше = хуже (температура). Порог = уже в зоне."""
    if val >= red:
        return "red"
    if val >= yellow:
        return "yellow"
    return "green"


def evaluate(m: dict, prev_state: str, cfg: Config) -> tuple[str, list[str]]:
    level = 0
    reasons: list[str] = []

    # --- RAM с гистерезисом ---
    avail = m["mem_avail_pct"]
    prev_red = prev_state == "red"
    prev_yellow = prev_state in ("yellow", "red")
    red_thr = cfg.ram_red_exit_pct if prev_red else cfg.ram_red_pct
    yellow_thr = cfg.ram_yellow_exit_pct if prev_yellow else cfg.ram_yellow_pct
    if avail < red_thr:
        level = 2
        reasons.append(f"RAM {avail:.0f}% free")
    elif avail < yellow_thr:
        level = max(level, 1)
        reasons.append(f"RAM {avail:.0f}% free")

    # --- спайки процессов ---
    for sp in m.get("spikes", []):
        level = 2
        reasons.append(f"{sp['name']} {sp['from_gb']:.1f}G→{sp['to_gb']:.1f}G")

    # --- одиночная прожора ---
    if m.get("biggest_pct", 0) >= cfg.biggest_proc_pct:
        level = 2
        reasons.append(f"{m['biggest_name']} {m['biggest_pct']:.0f}% RAM")

    # --- swap-шторм ---
    if m.get("swap_out_rate", 0) >= cfg.swap_out_red_mb_s:
        level = 2
        reasons.append(f"swap-out {m['swap_out_rate']:.0f}MB/s")

    # --- память: PSI-stall (предсмертное, full avg10) ---
    psi = m.get("mem_psi_full10")
    if psi is not None and psi >= cfg.psi_kill_pct:
        level = 2
        reasons.append(f"PSI full {psi:.0f}%")

    # --- VRAM (если доступна) ---
    vfree = m.get("vram_free_pct")
    if vfree is not None:
        if vfree < cfg.vram_red_pct:
            level = 2
            reasons.append(f"VRAM {vfree:.0f}% free")
        elif vfree < cfg.vram_yellow_pct:
            level = max(level, 1)
            reasons.append(f"VRAM {vfree:.0f}% free")

    # --- диск (если доступен) ---
    dfree = m.get("disk_free_pct")
    if dfree is not None:
        zone = free_zone(dfree, cfg.disk_yellow_pct, cfg.disk_red_pct)
        if zone == "red":
            level = 2
            reasons.append(f"Disk {dfree:.0f}% free")
        elif zone == "yellow":
            level = max(level, 1)
            reasons.append(f"Disk {dfree:.0f}% free")

    # --- температуры (если доступны) ---
    temp = m.get("temp_max_c")
    if temp is not None:
        label = m.get("temp_label") or "temp"
        zone = high_zone(temp, cfg.temp_yellow_c, cfg.temp_red_c)
        if zone == "red":
            level = 2
            reasons.append(f"{label} {temp:.0f}°C")
        elif zone == "yellow":
            level = max(level, 1)
            reasons.append(f"{label} {temp:.0f}°C")

    # --- load average ---
    if m.get("load1", 0) >= cfg.load_yellow_factor * m.get("ncpu", 1):
        level = max(level, 1)
        reasons.append(f"load {m['load1']:.0f}")

    return LEVELS[level], reasons
