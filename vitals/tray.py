"""Трей-приложение (GTK3 + AyatanaAppIndicator3).

Меню строится ОДИН раз и обновляется на месте — иначе оно закрывалось бы
каждый тик (это и был баг «менюха быстро исчезает»).
"""
from __future__ import annotations

import os
import signal
import subprocess

from .config import Config, LOG_PATH, GB, save_config
from .evaluator import LEVELS, evaluate
from .iconset import ensure_icons
from .notify import log_event, notify
from .sampler import Sampler
from .tracker import ProcessTracker
from . import gpu as gpu_mod
from . import fullscreen as fs_mod


class App:
    def __init__(self, cfg: Config):
        import gi
        gi.require_version("Gtk", "3.0")
        gi.require_version("AyatanaAppIndicator3", "0.1")
        from gi.repository import Gtk, GLib, AyatanaAppIndicator3 as AppInd

        self.Gtk = Gtk
        self.GLib = GLib
        self.cfg = cfg
        self.icons = ensure_icons()
        self.sampler = Sampler(cfg)
        self.tracker = ProcessTracker(cfg)
        self.state = "green"
        self.row_targets: list[tuple | None] = [None] * cfg.top_n

        self.ind = AppInd.Indicator.new(
            "vitals", self.icons["green"],
            AppInd.IndicatorCategory.SYSTEM_SERVICES,
        )
        self.ind.set_status(AppInd.IndicatorStatus.ACTIVE)
        self.ind.set_icon_full(self.icons["green"], "vitals")
        self._build_menu()

        log_event("vitals started")
        self.tick()
        GLib.timeout_add_seconds(cfg.sample_interval, self.tick)

    # ------------------------------------------------------------------ menu
    def _build_menu(self) -> None:
        Gtk = self.Gtk
        menu = Gtk.Menu()

        self.hdr = Gtk.MenuItem(label="…")
        self.hdr.set_sensitive(False)
        menu.append(self.hdr)

        self.vram_item = Gtk.MenuItem(label="")
        self.vram_item.set_sensitive(False)
        menu.append(self.vram_item)

        menu.append(Gtk.SeparatorMenuItem())

        self.proc_items = []
        for i in range(self.cfg.top_n):
            item = Gtk.MenuItem(label="")
            sub = Gtk.Menu()
            kill = Gtk.MenuItem(label="Kill (SIGTERM→SIGKILL)")
            kill.connect("activate", self._on_kill_row, i)
            sub.append(kill)
            item.set_submenu(sub)
            menu.append(item)
            self.proc_items.append({"item": item, "kill": kill})

        menu.append(Gtk.SeparatorMenuItem())

        self.mute_item = Gtk.CheckMenuItem(label="Молчать в полноэкранном")
        self.mute_item.set_active(self.cfg.mute_in_fullscreen)
        self.mute_item.connect("toggled", self._on_toggle_mute)
        menu.append(self.mute_item)

        logitem = Gtk.MenuItem(label="Открыть лог")
        logitem.connect("activate", lambda _w: subprocess.Popen(["xdg-open", LOG_PATH]))
        menu.append(logitem)

        quititem = Gtk.MenuItem(label="Выход")
        quititem.connect("activate", lambda _w: self.Gtk.main_quit())
        menu.append(quititem)

        menu.show_all()
        self.menu = menu
        self.ind.set_menu(menu)  # вызывается ОДИН раз

    def _update_menu(self, header: str, top, vram: dict | None) -> None:
        self.hdr.set_label(header)

        if vram is not None:
            self.vram_item.set_label(
                f"VRAM {vram['used_gb']:.1f}/{vram['total_gb']:.0f}G "
                f"({vram['free_pct']:.0f}% free)"
            )
            self.vram_item.show()
        else:
            self.vram_item.hide()

        for i, row in enumerate(self.proc_items):
            if i < len(top):
                p = top[i]
                row["item"].set_label(f"{p.name}  {p.rss / GB:.1f}G")
                row["item"].show()
                self.row_targets[i] = (p.pid, p.name, p.mine)
                row["kill"].set_sensitive(p.mine)
                row["kill"].set_label(
                    "Kill (SIGTERM→SIGKILL)" if p.mine else "чужой — не трогаем"
                )
            else:
                row["item"].hide()
                self.row_targets[i] = None

    # ----------------------------------------------------------------- events
    def _on_toggle_mute(self, widget) -> None:
        self.cfg.mute_in_fullscreen = widget.get_active()
        save_config(self.cfg)
        log_event(f"mute_in_fullscreen -> {self.cfg.mute_in_fullscreen}")

    def _on_kill_row(self, _widget, index: int) -> None:
        tgt = self.row_targets[index]
        if not tgt:
            return
        pid, name, mine = tgt
        if not mine:
            return
        self._kill(pid, name)

    def _kill(self, pid: int, name: str) -> None:
        try:
            os.kill(pid, signal.SIGTERM)
            log_event(f"KILL SIGTERM {name} ({pid})")
            notify("vitals", f"Послал SIGTERM: {name} ({pid})")
        except ProcessLookupError:
            return
        except PermissionError:
            notify("vitals", f"Нет прав убить {name} ({pid})", urgent=True)
            return

        def hard_kill():
            import psutil
            if psutil.pid_exists(pid):
                try:
                    os.kill(pid, signal.SIGKILL)
                    log_event(f"KILL SIGKILL {name} ({pid})")
                except OSError:
                    pass
            return False

        self.GLib.timeout_add(3000, hard_kill)

    # ------------------------------------------------------------------- tick
    def tick(self) -> bool:
        m = self.sampler.sample(self.tracker)

        vram = None
        if self.cfg.monitor_vram:
            try:
                vram = gpu_mod.gpu_usage(self.cfg)
            except OSError:
                vram = None
        if vram is not None:
            m["vram_free_pct"] = vram["free_pct"]

        new_state, reasons = evaluate(m, self.state, self.cfg)
        if self.cfg.force_state:
            new_state = self.cfg.force_state
            reasons = reasons or ["(simulate)"]

        header = f"RAM {m['mem_avail_gb']:.1f}G free ({m['mem_avail_pct']:.0f}%)"
        self._update_menu(header, m["top"], vram)

        self.ind.set_icon_full(self.icons[new_state], header)
        self.ind.set_label(
            "" if new_state == "green" else f"{m['mem_avail_pct']:.0f}%", "100%"
        )

        muted = self.cfg.mute_in_fullscreen and fs_mod.is_fullscreen()
        rank = LEVELS.index(new_state)
        prev_rank = LEVELS.index(self.state)

        for sp in m["spikes"]:
            msg = f"{sp['name']}: {sp['from_gb']:.1f}G→{sp['to_gb']:.1f}G"
            log_event(f"SPIKE {msg}")
            if not muted:
                notify("⚠ Спайк памяти", msg, urgent=True)

        if rank > prev_rank and rank >= 1:
            log_event(f"STATE {self.state}->{new_state}: {'; '.join(reasons)}")
            if not muted:
                notify(
                    f"{'🔴' if rank == 2 else '🟡'} Давление ресурсов",
                    "; ".join(reasons) or header,
                    urgent=(rank == 2),
                )
        elif rank < prev_rank:
            log_event(f"STATE {self.state}->{new_state} (recovered)")

        self.state = new_state
        return True

    def run(self) -> None:
        self.Gtk.main()
