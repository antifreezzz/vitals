"""CLI vitals: трей-демон / --once / --simulate / --install-autostart."""
from __future__ import annotations

import argparse
import os
import sys

from .config import Config, GB, load_config
from .evaluator import LEVELS, evaluate
from .sampler import Sampler
from .tracker import ProcessTracker
from . import gpu as gpu_mod


def run_once(cfg: Config) -> None:
    sampler = Sampler(cfg)
    tracker = ProcessTracker(cfg)
    m = sampler.sample(tracker)
    vram = gpu_mod.gpu_usage(cfg) if cfg.monitor_vram else None
    if vram is not None:
        m["vram_free_pct"] = vram["free_pct"]
    state, reasons = evaluate(m, "green", cfg)

    print(f"state    : {state}")
    print(f"reasons  : {', '.join(reasons) or '—'}")
    print(f"RAM free : {m['mem_avail_gb']:.1f}G ({m['mem_avail_pct']:.0f}%)")
    print(f"swap-out : {m['swap_out_rate']:.1f} MB/s")
    psi = m.get("mem_psi_full10")
    if psi is not None:
        print(f"PSI full : {psi:.1f}%  (some {m.get('mem_psi_some10', 0.0):.1f}%)")
    else:
        print("PSI full : недоступен")
    print(f"load1    : {m['load1']:.2f} / {m['ncpu']} cpu")
    if m.get("disk_free_pct") is not None:
        print(f"Disk     : {m['disk_free_gb']:.0f}G free "
              f"({m['disk_free_pct']:.0f}%) [{cfg.disk_path}]")
    else:
        print("Disk     : недоступен")
    if m.get("temp_max_c") is not None:
        print(f"Temp     : {m['temp_max_c']:.0f}°C ({m['temp_label']})")
    else:
        print("Temp     : недоступна")
    print(f"biggest  : {m['biggest_name']} ({m['biggest_pct']:.0f}% RAM)")
    if vram is not None:
        print(f"VRAM     : {vram['used_gb']:.1f}/{vram['total_gb']:.0f}G "
              f"({vram['free_pct']:.0f}% free)")
        for name, gb in vram["top"]:
            print(f"   gpu  {gb:5.2f}G  {name}")
    else:
        print("VRAM     : недоступна")
    print("top RAM:")
    for p in m["top"]:
        tag = "" if p.mine else ", чужой"
        print(f"  {p.rss / GB:5.1f}G  {p.name}  (pid {p.pid}{tag})")


def install_autostart() -> None:
    autodir = os.path.expanduser("~/.config/autostart")
    os.makedirs(autodir, exist_ok=True)
    target = os.path.join(autodir, "vitals.desktop")
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    runpy = os.path.join(root, "run.py")
    content = (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=vitals\n"
        "Comment=Трей-монитор давления ресурсов (RAM/VRAM/swap/load)\n"
        f"Exec={sys.executable} {runpy}\n"
        "Icon=utilities-system-monitor\n"
        "Terminal=false\n"
        "X-GNOME-Autostart-enabled=true\n"
    )
    with open(target, "w") as f:
        f.write(content)
    print(f"Автозапуск установлен: {target}")


def main() -> None:
    ap = argparse.ArgumentParser(prog="vitals", description="Трей-монитор ресурсов")
    ap.add_argument("--once", action="store_true", help="один замер в stdout, без трея")
    ap.add_argument("--simulate", choices=LEVELS, help="форсить состояние для проверки")
    ap.add_argument("--install-autostart", action="store_true", help="положить .desktop в автозапуск")
    args = ap.parse_args()

    cfg = load_config()

    if args.install_autostart:
        install_autostart()
        return
    if args.once:
        run_once(cfg)
        return
    if args.simulate:
        cfg.force_state = args.simulate

    from .tray import App  # импорт GTK только когда реально нужен трей
    App(cfg).run()


if __name__ == "__main__":
    main()
