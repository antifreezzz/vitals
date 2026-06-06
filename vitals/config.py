"""Конфиг vitals: датакласс + чтение/запись TOML в ~/.config/vitals/."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field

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

# процессы, которые авто-kill НЕ трогает никогда (сессионные демоны).
# Сам vitals защищён по PID в killer.py, не по имени — чтобы не запрещать
# убивать обычные python-прожоры.
DEFAULT_PROTECT_NAMES = [
    "gnome-shell", "mutter", "gdm", "Xorg", "Xwayland",
    "kwin_x11", "kwin_wayland", "plasmashell",
    "systemd", "systemd-logind", "dbus-daemon",
    "pipewire", "pipewire-pulse", "wireplumber", "pulseaudio",
    "sshd",
]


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
    # диск (свободно% на основном разделе)
    monitor_disk: bool = True
    disk_path: str = "/"              # за каким путём следить
    disk_yellow_pct: float = 10.0     # free% ниже -> yellow
    disk_red_pct: float = 5.0         # free% ниже -> red
    # температуры (psutil.sensors_temperatures)
    monitor_temp: bool = True
    temp_yellow_c: float = 85.0       # °C самого горячего сенсора -> yellow
    temp_red_c: float = 95.0          # °C -> red
    temp_chips: list[str] = field(default_factory=list)  # пусто = все чипы
    # поведение
    top_n: int = 3                    # прожор в меню
    track_n: int = 15                 # процессов трекать на спайки
    mute_in_fullscreen: bool = True   # глушить попапы в полноэкранном
    # авто-kill (предсмертное состояние по PSI)
    auto_kill: bool = False            # мастер-выключатель авто-kill
    psi_kill_pct: float = 40.0         # full avg10 % → предсмертное (НЕ some!)
    psi_kill_secs: int = 5             # держаться столько перед резом
    kill_grace_secs: int = 5           # SIGTERM → ждать → SIGKILL
    kill_cooldown_secs: int = 20       # тишина после авто-kill
    kill_min_rss_gb: float = 1.0       # не трогать процессы мельче
    kill_min_growth_gb: float = 1.0    # «раскачивает лодку» = вырос ≥ за окно
    protect_names: list[str] = field(default_factory=lambda: list(DEFAULT_PROTECT_NAMES))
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
    ("monitor_disk", "следить за свободным местом на диске"),
    ("disk_path", "путь, по которому мерить свободное место"),
    ("disk_yellow_pct", "диск free% ниже -> yellow"),
    ("disk_red_pct", "диск free% ниже -> red"),
    ("monitor_temp", "следить за температурами (sensors)"),
    ("temp_yellow_c", "°C самого горячего сенсора -> yellow"),
    ("temp_red_c", "°C самого горячего сенсора -> red"),
    ("temp_chips", "чипы-сенсоры для слежки (пусто = все)"),
    ("auto_kill", "АВТО-kill виновника в предсмертном состоянии (PSI)"),
    ("psi_kill_pct", "PSI full avg10 % → резать (НЕ some)"),
    ("psi_kill_secs", "держаться выше порога столько секунд перед резом"),
    ("kill_grace_secs", "SIGTERM → ждать → SIGKILL, сек"),
    ("kill_cooldown_secs", "тишина после авто-kill, сек"),
    ("kill_min_rss_gb", "не авто-killить процессы мельче, ГБ"),
    ("kill_min_growth_gb", "минимальный рост за окно, чтобы считаться виновником, ГБ"),
    ("protect_names", "имена процессов, неприкосновенные для авто-kill"),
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
        elif isinstance(v, list):
            inner = ", ".join(json.dumps(x) for x in v)
            val = f"[{inner}]"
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
