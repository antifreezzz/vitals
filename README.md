# vitals

A lightweight **system-tray monitor for resource pressure** on Linux/X11
desktops: **RAM, VRAM, swap and load** in a single indicator. The tray dot turns
green → yellow → red, a desktop notification fires when things get worse, and the
tray menu lists the top memory hogs with a one-click **Kill**.

The goal is to *see trouble coming before the machine locks up* — and to kill a
runaway process from the tray instead of hitting the reset button.

## What it watches

| State | Triggers |
|-------|----------|
| 🟢 green  | everything is fine |
| 🟡 yellow | RAM free < 25%, VRAM free < 20%, or load1 > 1.5 × cores |
| 🔴 red    | RAM free < 12%, a process spikes ≥ 4 GB in 30 s, one process > 50% of RAM, VRAM free < 8%, or a swap-out storm |

- **VRAM** is read **without root** via DRM `fdinfo` (`drm-resident-local0`,
  de-duplicated by `drm-client-id`); total capacity comes from the prefetchable
  PCI BAR. Developed and tested on an Intel discrete GPU (i915); should work on
  any DRM driver that exposes per-client `local` memory in `fdinfo`.
- **RSS spikes** are detected over a 30 s window — a sudden multi-GB jump is the
  kind of event that drives a desktop into reclaim-livelock.
- Notifications (`notify-send`) fire only on **transitions** into yellow/red and
  on spikes — not every tick. Everything is logged to
  `~/.config/vitals/vitals.log`.
- **Hysteresis** keeps the icon from flickering at a threshold boundary.
- **Fullscreen** (games/video): popups are muted by default while a fullscreen
  window is focused — the icon still changes color and the log still records.
  A **"Mute in fullscreen"** toggle lives in the tray menu.

## Requirements

System Python 3 plus a few packages that ship with most desktops — no virtualenv
needed:

```bash
# Debian/Ubuntu
sudo apt install python3-psutil python3-gi gir1.2-ayatanaappindicator3-0.1 \
                 libnotify-bin x11-utils
```

(`libnotify-bin` provides `notify-send`, `x11-utils` provides `xprop`.)

## Usage

```bash
python3 run.py                 # run the tray daemon
python3 run.py --once          # print one snapshot (RAM + VRAM + processes)
python3 run.py --simulate red  # force a color to test the icon/notification
python3 run.py --install-autostart   # add an autostart .desktop entry
# or as a module:
python3 -m vitals --once
```

## Configuration

All thresholds live in `~/.config/vitals/config.toml`, created on first run with
inline comments. Edit a value and restart the daemon. The fullscreen-mute toggle
is persisted there automatically when switched from the menu.

## Tests

```bash
python3 -m pytest tests/ -q
# or, without pytest:
for t in tests/test_*.py; do python3 "$t"; done
```

Covers the pure logic: `evaluate()` (thresholds / hysteresis / VRAM),
`ProcessTracker` (spike detection), and DRM `fdinfo` parsing.

## Layout

```
vitals/
  config.py      # Config + TOML
  sampler.py     # RAM/swap/load + processes (psutil)
  gpu.py         # VRAM via DRM fdinfo
  tracker.py     # RSS spike detection
  evaluator.py   # pure state logic (unit-tested)
  fullscreen.py  # fullscreen-window detection (xprop)
  notify.py      # notify-send + logging
  iconset.py     # SVG icon generation
  tray.py        # GTK AppIndicator
  __main__.py    # CLI
run.py           # launcher
tests/
```

## License

MIT
