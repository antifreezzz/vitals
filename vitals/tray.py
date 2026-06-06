"""Трей-приложение (GTK3 + AyatanaAppIndicator3).

Меню строится ОДИН раз и обновляется на месте — иначе оно закрывалось бы
каждый тик (это и был баг «менюха быстро исчезает»).
"""
from __future__ import annotations

import os
import signal
import subprocess

from .config import Config, LOG_PATH, GB, save_config
from .evaluator import LEVELS, evaluate, free_zone, high_zone
from .iconset import ensure_icons
from .notify import Notifier, log_event, notify
from .sampler import Sampler
from .tracker import ProcessTracker
from . import gpu as gpu_mod
from . import fullscreen as fs_mod
from .killer import AutoKiller
from .identify import label_for

# Цвет несём emoji-точкой в тексте пункта: под AppIndicator меню рендерит хост
# панели через dbusmenu, и Pango-разметка (цвет/жирный) может не примениться.
DOT = {"green": "🟢", "yellow": "🟡", "red": "🔴"}


def _dot(zone: str, always: bool = False) -> str:
    """Префикс-точка по зоне. Для green возвращает пусто, если not always."""
    if zone == "green" and not always:
        return ""
    return DOT[zone] + " "


class App:
    def __init__(self, cfg: Config):
        import gi
        gi.require_version("Gtk", "3.0")
        gi.require_version("AyatanaAppIndicator3", "0.1")
        from gi.repository import Gtk, GLib, AyatanaAppIndicator3 as AppInd

        # libayatana-appindicator печатает deprecation-WARNING в stderr при
        # создании индикатора — апстрим-косметика, не наша. Глушим её домен,
        # чтобы foreground-запуск был чистым.
        GLib.log_set_handler(
            "libayatana-appindicator",
            GLib.LogLevelFlags.LEVEL_WARNING
            | GLib.LogLevelFlags.FLAG_FATAL
            | GLib.LogLevelFlags.FLAG_RECURSION,
            lambda *a: None,
        )

        self.Gtk = Gtk
        self.GLib = GLib
        self.cfg = cfg
        self.icons = ensure_icons()
        self.sampler = Sampler(cfg)
        self.tracker = ProcessTracker(cfg)
        self.autokiller = AutoKiller(cfg)
        self.notifier = Notifier()
        self._last_body: str | None = None
        self._last_rank: int | None = None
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

        # Информационные строки оставляем sensitive (иначе тема рисует их
        # серыми и нечитаемыми). Клик по ним ничего не делает — обработчика нет.
        self.hdr = Gtk.MenuItem(label="…")
        menu.append(self.hdr)

        self.vram_item = Gtk.MenuItem(label="")
        menu.append(self.vram_item)

        self.disk_item = Gtk.MenuItem(label="")
        menu.append(self.disk_item)

        self.temp_item = Gtk.MenuItem(label="")
        menu.append(self.temp_item)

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

        self.autokill_item = Gtk.CheckMenuItem(label="Авто-kill при предсмертном (PSI)")
        self.autokill_item.set_active(self.cfg.auto_kill)
        self.autokill_item.connect("toggled", self._on_toggle_autokill)
        menu.append(self.autokill_item)

        logitem = Gtk.MenuItem(label="Открыть лог")
        logitem.connect("activate", lambda _w: subprocess.Popen(["xdg-open", LOG_PATH]))
        menu.append(logitem)

        quititem = Gtk.MenuItem(label="Выход")
        quititem.connect("activate", lambda _w: self.Gtk.main_quit())
        menu.append(quititem)

        menu.show_all()
        self.menu = menu
        self.ind.set_menu(menu)  # вызывается ОДИН раз

    def _update_menu(self, header: str, m: dict, vram: dict | None,
                     state: str) -> None:
        cfg = self.cfg
        # заголовок: точка по общему состоянию (показываем всегда, даже green)
        self.hdr.set_label(_dot(state, always=True) + header)

        if vram is not None:
            zone = free_zone(vram["free_pct"], cfg.vram_yellow_pct, cfg.vram_red_pct)
            self.vram_item.set_label(
                _dot(zone) + f"VRAM {vram['used_gb']:.1f}/{vram['total_gb']:.0f}G "
                f"({vram['free_pct']:.0f}% free)"
            )
            self.vram_item.show()
        else:
            self.vram_item.hide()

        dfree = m.get("disk_free_pct")
        if dfree is not None:
            zone = free_zone(dfree, cfg.disk_yellow_pct, cfg.disk_red_pct)
            self.disk_item.set_label(
                _dot(zone) + f"Disk {m['disk_free_gb']:.0f}G free ({dfree:.0f}%)"
            )
            self.disk_item.show()
        else:
            self.disk_item.hide()

        temp = m.get("temp_max_c")
        if temp is not None:
            zone = high_zone(temp, cfg.temp_yellow_c, cfg.temp_red_c)
            self.temp_item.set_label(
                _dot(zone) + f"Temp {temp:.0f}°C ({m.get('temp_label') or '?'})"
            )
            self.temp_item.show()
        else:
            self.temp_item.hide()

        top = m["top"]
        for i, row in enumerate(self.proc_items):
            if i < len(top):
                p = top[i]
                row["item"].set_label(f"{label_for(p.pid, p.name)}  {p.rss / GB:.1f}G")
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

    def _on_toggle_autokill(self, widget) -> None:
        self.cfg.auto_kill = widget.get_active()
        save_config(self.cfg)
        log_event(f"auto_kill -> {self.cfg.auto_kill}")

    def _on_kill_row(self, _widget, index: int) -> None:
        tgt = self.row_targets[index]
        if not tgt:
            return
        pid, name, mine = tgt
        if not mine:
            return
        self._kill(pid, name)

    def _kill(self, pid: int, name: str, auto: bool = False, detail: str = "") -> None:
        label = label_for(pid, name)
        tag = "AUTO-KILL" if auto else "KILL"
        suffix = f" [{detail}]" if detail else ""
        try:
            os.kill(pid, signal.SIGTERM)
            log_event(f"{tag} SIGTERM {label} ({pid}){suffix}")
        except ProcessLookupError:
            return
        except PermissionError:
            self.notifier.update("vitals", f"Нет прав убить {label} ({pid})", urgent=True)
            return

        if auto:
            self.notifier.update("🔪 Авто-kill", f"{label} ({pid})", urgent=True)
        else:
            notify("vitals", f"Послал SIGTERM: {label} ({pid})")

        grace_ms = max(1, self.cfg.kill_grace_secs) * 1000

        def hard_kill():
            import psutil
            if psutil.pid_exists(pid):
                try:
                    os.kill(pid, signal.SIGKILL)
                    log_event(f"{tag} SIGKILL {label} ({pid})")
                except OSError:
                    pass
            return False

        self.GLib.timeout_add(grace_ms, hard_kill)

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
        self._update_menu(header, m, vram, new_state)

        self.ind.set_icon_full(self.icons[new_state], header)
        self.ind.set_label(
            "" if new_state == "green" else f"{m['mem_avail_pct']:.0f}%", "100%"
        )

        muted = self.cfg.mute_in_fullscreen and fs_mod.is_fullscreen()
        rank = LEVELS.index(new_state)
        prev_rank = LEVELS.index(self.state)

        # журнал спайков/переходов (как раньше) — без отдельных попапов
        for sp in m["spikes"]:
            log_event(f"SPIKE {sp['name']}: {sp['from_gb']:.1f}G→{sp['to_gb']:.1f}G")
        if rank > prev_rank and rank >= 1:
            log_event(f"STATE {self.state}->{new_state}: {'; '.join(reasons)}")
        elif rank < prev_rank:
            log_event(f"STATE {self.state}->{new_state} (recovered)")

        # --- авто-kill виновника в предсмертном состоянии ---
        victim = self.autokiller.decide(m)
        if victim is not None:
            # _kill сам показывает попап «🔪 Авто-kill <жертва>». Не перетираем
            # его попапом давления в этом же тике — пусть юзер увидит, кого убили.
            # Сбрасываем _last_*, чтобы попап давления честно вернулся след. тиком.
            pct = victim.rss / self.sampler.total * 100
            psi = m.get("mem_psi_full10") or 0.0
            detail = f"rss={victim.rss / GB:.1f}G {pct:.0f}%RAM PSI={psi:.0f}%"
            self._kill(victim.pid, victim.name, auto=True, detail=detail)
            self._last_body, self._last_rank = None, None

        # --- одна живая всплывашка ---
        elif rank >= 1 and not muted:
            body = "; ".join(reasons) or header
            if body != self._last_body or rank != self._last_rank:
                self.notifier.update(
                    "🔴 Давление ресурсов" if rank == 2 else "🟡 Давление ресурсов",
                    body, urgent=(rank == 2),
                )
                self._last_body, self._last_rank = body, rank
        elif rank == 0 and self._last_rank is not None:
            self.notifier.close()
            self._last_body, self._last_rank = None, None

        self.state = new_state
        return True

    def run(self) -> None:
        self.Gtk.main()
