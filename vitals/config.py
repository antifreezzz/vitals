"""Конфиг vitals: датакласс + чтение/запись TOML в ~/.config/vitals/."""
from __future__ import annotations

import os
from dataclasses import dataclass

try:
    import tomllib  # py3.11+
except ModuleNotFoundError:  # pragma: no cover
    tomllib = None

APP = "vitals"
CONFIG_DIR = os.path.expanduser(f"~/.config/{APP}")
CONFIG_PATH = os.path.join(CONFIG_DIR, "config.toml")
ICON_DIR = os.path.join(CONFIG_DIR, "icons")
LOG_PATH = os.path.join(CONFIG_DIR, "vitals.log")

GB = 1024 ** 3
MB = 1024 ** 2


@dataclass
class Config:
    # частота/окна
    sample_interval: int = 3          # сек между замерами
    spike_window: int = 30            # окно детекта спайка RSS, сек
    # RAM
    spike_gb: float = 4.0             # прыжок RSS процесса за окно -> алерт
    biggest_proc_pct: float = 50.0    # один процесс > N% всей RAM -> red
    ram_yellow_pct: float = 25.0      # RAM free% ниже -> yellow
    ram_red_pct: float = 12.0         # RAM free% ниже -> red
    ram_yellow_exit_pct: float = 29.0 # гистерезис выхода из yellow
    ram_red_exit_pct: float = 16.0    # гистерезис выхода из red
    # swap / load
    swap_out_red_mb_s: float = 20.0   # устойчивый pswpout -> red
    load_yellow_factor: float = 1.5   # load1 > factor*ncpu -> yellow
    # VRAM
    monitor_vram: bool = True
    vram_yellow_pct: float = 20.0     # VRAM free% ниже -> yellow
    vram_red_pct: float = 8.0         # VRAM free% ниже -> red
    vram_total_gb: float = 0.0        # 0 = автоопределение из PCI BAR
    # поведение
    top_n: int = 3                    # прожор в меню
    track_n: int = 15                 # процессов трекать на спайки
    mute_in_fullscreen: bool = True   # глушить попапы в полноэкранном
    # рантайм-онли (не пишется в конфиг)
    force_state: str | None = None


# Поля, которые сериализуются в config.toml (с комментариями)
_EDITABLE: list[tuple[str, str]] = [
    ("sample_interval", "секунд между замерами"),
    ("spike_window", "окно детекта спайка RSS, сек"),
    ("spike_gb", "прыжок RSS процесса за окно (ГБ) -> алерт"),
    ("biggest_proc_pct", "один процесс > N% всей RAM -> red"),
    ("ram_yellow_pct", "RAM free% ниже -> yellow"),
    ("ram_red_pct", "RAM free% ниже -> red"),
    ("ram_yellow_exit_pct", "гистерезис выхода из yellow"),
    ("ram_red_exit_pct", "гистерезис выхода из red"),
    ("swap_out_red_mb_s", "устойчивый swap-out (МБ/с) -> red"),
    ("load_yellow_factor", "load1 > factor*ncpu -> yellow"),
    ("monitor_vram", "следить за видеопамятью"),
    ("vram_yellow_pct", "VRAM free% ниже -> yellow"),
    ("vram_red_pct", "VRAM free% ниже -> red"),
    ("vram_total_gb", "ёмкость VRAM в ГБ (0 = автоопределение)"),
    ("top_n", "сколько прожор показывать в меню"),
    ("track_n", "сколько процессов трекать на спайки"),
    ("mute_in_fullscreen", "глушить попапы в полноэкранном режиме"),
]


def render_toml(cfg: Config) -> str:
    lines = ["# vitals — конфиг. Меняй значения и перезапусти демон.", ""]
    for field, comment in _EDITABLE:
        v = getattr(cfg, field)
        if isinstance(v, bool):
            val = "true" if v else "false"
        elif isinstance(v, str):
            val = f'"{v}"'
        else:
            val = str(v)
        if comment:
            lines.append(f"# {comment}")
        lines.append(f"{field} = {val}")
        lines.append("")
    return "\n".join(lines)


def load_config() -> Config:
    cfg = Config()
    os.makedirs(CONFIG_DIR, exist_ok=True)
    if not os.path.exists(CONFIG_PATH):
        save_config(cfg)
        return cfg
    if tomllib is None:
        return cfg
    try:
        with open(CONFIG_PATH, "rb") as f:
            data = tomllib.load(f)
        for field, _ in _EDITABLE:
            if field in data:
                setattr(cfg, field, data[field])
    except (OSError, ValueError):
        pass
    return cfg


def save_config(cfg: Config) -> None:
    os.makedirs(CONFIG_DIR, exist_ok=True)
    try:
        with open(CONFIG_PATH, "w") as f:
            f.write(render_toml(cfg))
    except OSError:
        pass
