# vitals: умный авто-kill + одна живая всплывашка — план реализации

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Научить vitals в предсмертном состоянии системы (PSI-stall) автоматически убивать «раскачивающий лодку» процесс — под opt-in выключателем, с предохранителями — и схлопнуть спам нотификаций в одну живую всплывашку.

**Architecture:** Решение об убийстве — чистая, тестируемая без GTK логика в новом `killer.py` (по образцу `evaluator.py`): триггер по `/proc/pressure/memory` (`full avg10`), жертва — процесс с максимальным ростом RSS за окно среди разрешённых. Стейтфул-обёртка `AutoKiller` держит удержание PSI и cooldown. Нотификации переходят на удерживаемый хэндл `Notifier` с обновлением на месте.

**Tech Stack:** Python 3.11+, psutil, GTK3/AyatanaAppIndicator3, libnotify (gi `Notify`), `/proc/pressure/memory` (PSI), pytest.

**Спецификация:** `docs/superpowers/specs/2026-06-03-vitals-smart-autokill-design.md`

---

## Раскладка по файлам

| Файл | Ответственность | Действие |
|------|-----------------|----------|
| `vitals/config.py` | новые поля + дефолтный белый список + сериализация `list[str]` | Modify |
| `vitals/sampler.py` | чтение PSI + рост по pid в метрики | Modify |
| `vitals/tracker.py` | метод «рост RSS за окно по каждому pid» | Modify |
| `vitals/evaluator.py` | PSI-stall как причина red | Modify |
| `vitals/killer.py` | чистый выбор жертвы + `AutoKiller` (PSI-hold, cooldown) | **Create** |
| `vitals/identify.py` | человекочитаемый ярлык процесса по cmdline+родителю | **Create** |
| `vitals/notify.py` | `Notifier` — одна удерживаемая всплывашка с фоллбэками | Modify |
| `vitals/tray.py` | интеграция AutoKiller в tick, живая всплывашка, тумблер auto_kill, ярлык жертвы | Modify |
| `vitals/__main__.py` | строка PSI в `--once` | Modify |
| `tests/test_config.py` | сериализация list + новые дефолты | **Create** |
| `tests/test_sampler_psi.py` | парс `/proc/pressure/memory` | **Create** |
| `tests/test_tracker.py` | рост по pid | Modify |
| `tests/test_evaluator.py` | PSI red | Modify |
| `tests/test_killer.py` | матрица выбора жертвы + decide | **Create** |
| `tests/test_identify.py` | формат ярлыка | **Create** |
| `tests/test_notify.py` | сборка аргументов notify-send | **Create** |

Запуск тестов: из корня репозитория `python -m pytest tests/ -v` (тесты сами добавляют корень в `sys.path`).

---

## Task 1: Конфиг — новые поля, белый список, сериализация списков

**Files:**
- Modify: `vitals/config.py`
- Test: `tests/test_config.py` (create)

- [ ] **Step 1: Написать падающий тест**

Create `tests/test_config.py`:

```python
"""Тесты конфига: новые поля авто-kill и сериализация list[str] в TOML."""
import os
import sys
import tomllib

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vitals.config import Config, render_toml, DEFAULT_PROTECT_NAMES


def test_defaults_present():
    c = Config()
    assert c.auto_kill is False
    assert c.psi_kill_pct == 40.0
    assert c.psi_kill_secs == 5
    assert c.kill_grace_secs == 5
    assert c.kill_cooldown_secs == 20
    assert c.kill_min_rss_gb == 1.0
    assert c.kill_min_growth_gb == 1.0
    assert c.protect_names == DEFAULT_PROTECT_NAMES


def test_protect_names_is_independent_copy():
    a, b = Config(), Config()
    a.protect_names.append("zzz")
    assert "zzz" not in b.protect_names  # не общий мутабельный дефолт


def test_render_toml_serializes_list_and_bool():
    text = render_toml(Config(protect_names=["foo", "bar"], auto_kill=True))
    data = tomllib.loads(text)
    assert data["protect_names"] == ["foo", "bar"]
    assert data["auto_kill"] is True
    assert data["psi_kill_pct"] == 40.0
```

- [ ] **Step 2: Запустить — убедиться, что падает**

Run: `python -m pytest tests/test_config.py -v`
Expected: FAIL (ImportError: `DEFAULT_PROTECT_NAMES` / отсутствуют поля)

- [ ] **Step 3: Реализация в `vitals/config.py`**

Изменить импорт dataclasses (добавить `field`):

```python
from dataclasses import dataclass, field
```

Добавить константу после `MB = 1024 ** 2`:

```python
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
```

В датаклассе `Config`, перед строкой `# рантайм-онли (не пишется в конфиг)`, добавить блок:

```python
    # авто-kill (предсмертное состояние по PSI)
    auto_kill: bool = False            # мастер-выключатель авто-kill
    psi_kill_pct: float = 40.0         # full avg10 % → предсмертное (НЕ some!)
    psi_kill_secs: int = 5             # держаться столько перед резом
    kill_grace_secs: int = 5           # SIGTERM → ждать → SIGKILL
    kill_cooldown_secs: int = 20       # тишина после авто-kill
    kill_min_rss_gb: float = 1.0       # не трогать процессы мельче
    kill_min_growth_gb: float = 1.0    # «раскачивает лодку» = вырос ≥ за окно
    protect_names: list[str] = field(default_factory=lambda: list(DEFAULT_PROTECT_NAMES))
```

В список `_EDITABLE` добавить строки перед `("top_n", ...)`:

```python
    ("auto_kill", "АВТО-kill виновника в предсмертном состоянии (PSI)"),
    ("psi_kill_pct", "PSI full avg10 % → резать (НЕ some)"),
    ("psi_kill_secs", "держаться выше порога столько секунд перед резом"),
    ("kill_grace_secs", "SIGTERM → ждать → SIGKILL, сек"),
    ("kill_cooldown_secs", "тишина после авто-kill, сек"),
    ("kill_min_rss_gb", "не авто-killить процессы мельче, ГБ"),
    ("kill_min_growth_gb", "минимальный рост за окно, чтобы считаться виновником, ГБ"),
    ("protect_names", "имена процессов, неприкосновенные для авто-kill"),
```

В `render_toml`, в цепочке формирования `val`, добавить ветку для списков (перед `else:`):

```python
        elif isinstance(v, list):
            inner = ", ".join(f'"{x}"' for x in v)
            val = f"[{inner}]"
```

- [ ] **Step 4: Запустить — убедиться, что проходит**

Run: `python -m pytest tests/test_config.py -v`
Expected: PASS (3 passed)

- [ ] **Step 5: Коммит**

```bash
git add vitals/config.py tests/test_config.py
git commit -m "feat(config): поля авто-kill + белый список + сериализация list[str]"
```

---

## Task 2: Sampler читает PSI; evaluator знает про PSI-stall

**Files:**
- Modify: `vitals/sampler.py`
- Modify: `vitals/evaluator.py`
- Test: `tests/test_sampler_psi.py` (create)
- Test: `tests/test_evaluator.py` (modify)

- [ ] **Step 1: Написать падающий тест парсера PSI**

Create `tests/test_sampler_psi.py`:

```python
"""Тесты парса /proc/pressure/memory (на реальном сэмпле)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vitals.sampler import parse_pressure

SAMPLE = (
    "some avg10=1.23 avg60=0.40 avg300=0.09 total=5660697\n"
    "full avg10=42.50 avg60=0.30 avg300=0.09 total=5610645\n"
)


def test_parse_full_and_some():
    d = parse_pressure(SAMPLE)
    assert d["some_avg10"] == 1.23
    assert d["full_avg10"] == 42.50


def test_parse_empty_is_empty_dict():
    assert parse_pressure("") == {}


def test_parse_garbage_is_empty_dict():
    assert parse_pressure("not a pressure file\n") == {}
```

- [ ] **Step 2: Запустить — убедиться, что падает**

Run: `python -m pytest tests/test_sampler_psi.py -v`
Expected: FAIL (ImportError: `parse_pressure`)

- [ ] **Step 3: Реализация в `vitals/sampler.py`**

Добавить модульную функцию перед классом `Sampler`:

```python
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
```

В `Sampler.sample`, в возвращаемый dict добавить ключи (после `"swap_out_rate": ...`):

```python
            "mem_psi_full10": psi.get("full_avg10"),
            "mem_psi_some10": psi.get("some_avg10"),
```

и в начале `sample`, после `vm = psutil.virtual_memory()`, добавить:

```python
        psi = read_psi()
```

Также добавить в возвращаемый dict (после `"top": ...`) данные для killer:

```python
            "tracked": procs[: self.cfg.track_n],
            "growth": tracker.growth_by_pid(),
```

(`growth_by_pid` появится в Task 3 — этот шаг писать сразу с ним; если выполняете строго по порядку, временно верните `{}` и поправьте в Task 3. Рекомендуется выполнить Task 3 перед запуском tray, но юнит-тесты этого таска от `growth` не зависят.)

- [ ] **Step 4: Написать падающий тест PSI в evaluator**

В `tests/test_evaluator.py` добавить в конец файла:

```python
def test_red_psi_stall():
    state, reasons = evaluate(m(mem_psi_full10=50.0), "green", Config())
    assert state == "red" and any("PSI" in r for r in reasons)


def test_psi_below_threshold_ignored():
    assert evaluate(m(mem_psi_full10=10.0), "green", Config())[0] == "green"


def test_psi_absent_ignored():
    # нет ключа mem_psi_full10 -> PSI не влияет
    assert evaluate(m(), "green", Config())[0] == "green"
```

- [ ] **Step 5: Запустить — убедиться, что новые тесты падают**

Run: `python -m pytest tests/test_evaluator.py -k psi -v`
Expected: FAIL (`test_red_psi_stall`)

- [ ] **Step 6: Реализация в `vitals/evaluator.py`**

После блока `# --- swap-шторм ---` добавить:

```python
    # --- память: PSI-stall (предсмертное, full avg10) ---
    psi = m.get("mem_psi_full10")
    if psi is not None and psi >= cfg.psi_kill_pct:
        level = 2
        reasons.append(f"PSI full {psi:.0f}%")
```

- [ ] **Step 7: Запустить весь набор**

Run: `python -m pytest tests/test_sampler_psi.py tests/test_evaluator.py -v`
Expected: PASS (все)

- [ ] **Step 8: Коммит**

```bash
git add vitals/sampler.py vitals/evaluator.py tests/test_sampler_psi.py tests/test_evaluator.py
git commit -m "feat(sampler): чтение PSI + PSI-stall как причина red в evaluator"
```

---

## Task 3: Tracker — рост RSS за окно по каждому pid

**Files:**
- Modify: `vitals/tracker.py`
- Test: `tests/test_tracker.py` (modify)

- [ ] **Step 1: Написать падающий тест**

В `tests/test_tracker.py` добавить в конец:

```python
def test_growth_by_pid():
    tr = ProcessTracker(Config(spike_window=999))
    tr.update([P(1, "hog", int(2 * GB)), P(2, "calm", int(5 * GB))])
    tr.update([P(1, "hog", int(7 * GB)), P(2, "calm", int(5 * GB))])
    g = tr.growth_by_pid()
    assert g[1] == int(7 * GB) - int(2 * GB)  # вырос на 5G
    assert g[2] == 0                          # стабилен


def test_growth_empty_when_no_history():
    tr = ProcessTracker(Config())
    assert tr.growth_by_pid() == {}
```

- [ ] **Step 2: Запустить — убедиться, что падает**

Run: `python -m pytest tests/test_tracker.py -k growth -v`
Expected: FAIL (AttributeError: `growth_by_pid`)

- [ ] **Step 3: Реализация в `vitals/tracker.py`**

Добавить метод в класс `ProcessTracker` (после `update`):

```python
    def growth_by_pid(self) -> dict[int, int]:
        """Рост RSS за окно по каждому pid: текущий rss − минимум в окне."""
        out: dict[int, int] = {}
        for pid, h in self.hist.items():
            if not h:
                continue
            floor = min(r for _, r in h)
            out[pid] = h[-1][1] - floor
        return out
```

- [ ] **Step 4: Запустить — убедиться, что проходит**

Run: `python -m pytest tests/test_tracker.py -v`
Expected: PASS (все, включая старые)

- [ ] **Step 5: Коммит**

```bash
git add vitals/tracker.py tests/test_tracker.py
git commit -m "feat(tracker): growth_by_pid — рост RSS за окно по каждому pid"
```

---

## Task 4: Killer — выбор жертвы + AutoKiller (PSI-hold, cooldown)

**Files:**
- Create: `vitals/killer.py`
- Test: `tests/test_killer.py` (create)

- [ ] **Step 1: Написать падающий тест**

Create `tests/test_killer.py`:

```python
"""Тесты killer: выбор «раскачивающего лодку» + логика AutoKiller."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vitals.config import Config, GB
from vitals.killer import choose_victim, AutoKiller


class P:
    def __init__(self, pid, name, rss, mine=True):
        self.pid, self.name, self.rss, self.mine = pid, name, rss, mine


def _cfg(**over):
    base = dict(kill_min_rss_gb=1.0, kill_min_growth_gb=1.0, protect_names=["gnome-shell"])
    base.update(over)
    return Config(**base)


# ---- choose_victim ----

def test_picks_max_growth_not_max_rss():
    cands = [P(1, "ide", int(10 * GB)), P(2, "leak", int(4 * GB))]
    growth = {1: int(0.2 * GB), 2: int(5 * GB)}
    v = choose_victim(cands, growth, _cfg())
    assert v.pid == 2  # растущий, а не самый большой


def test_skips_protected():
    cands = [P(1, "gnome-shell", int(8 * GB))]
    growth = {1: int(6 * GB)}
    assert choose_victim(cands, growth, _cfg()) is None


def test_skips_not_mine():
    cands = [P(1, "leak", int(8 * GB), mine=False)]
    growth = {1: int(6 * GB)}
    assert choose_victim(cands, growth, _cfg()) is None


def test_skips_below_min_rss():
    cands = [P(1, "leak", int(0.5 * GB))]
    growth = {1: int(6 * GB)}
    assert choose_victim(cands, growth, _cfg()) is None


def test_none_when_nobody_grows():
    cands = [P(1, "ide", int(10 * GB))]
    growth = {1: int(0.1 * GB)}  # ниже kill_min_growth_gb
    assert choose_victim(cands, growth, _cfg()) is None


def test_excludes_self_pid():
    cands = [P(99, "leak", int(8 * GB))]
    growth = {99: int(6 * GB)}
    assert choose_victim(cands, growth, _cfg(), exclude_pids={99}) is None


# ---- AutoKiller ----

def _m(full, **over):
    base = dict(mem_psi_full10=full,
                tracked=[P(1, "leak", int(8 * GB))],
                growth={1: int(6 * GB)})
    base.update(over)
    return base


def test_disabled_never_kills():
    ak = AutoKiller(_cfg(auto_kill=False))
    assert ak.decide(_m(99.0), now=0.0) is None


def test_psi_none_no_kill():
    ak = AutoKiller(_cfg(auto_kill=True))
    assert ak.decide(_m(None), now=0.0) is None


def test_psi_below_threshold_no_kill():
    ak = AutoKiller(_cfg(auto_kill=True, psi_kill_pct=40.0))
    assert ak.decide(_m(10.0), now=0.0) is None


def test_requires_hold_before_kill():
    # psi_kill_secs=6, sample_interval=3 -> нужно 2 замера
    ak = AutoKiller(_cfg(auto_kill=True, psi_kill_pct=40.0,
                         psi_kill_secs=6, sample_interval=3))
    assert ak.decide(_m(50.0), now=0.0) is None     # 1-й замер
    v = ak.decide(_m(50.0), now=3.0)                 # 2-й замер
    assert v is not None and v.pid == 1


def test_cooldown_blocks_second_kill():
    ak = AutoKiller(_cfg(auto_kill=True, psi_kill_pct=40.0,
                         psi_kill_secs=1, sample_interval=3,
                         kill_cooldown_secs=20))
    assert ak.decide(_m(50.0), now=0.0).pid == 1     # убили
    assert ak.decide(_m(50.0), now=5.0) is None      # cooldown
    assert ak.decide(_m(50.0), now=25.0).pid == 1    # cooldown истёк


def test_no_victim_keeps_hold_no_cooldown():
    ak = AutoKiller(_cfg(auto_kill=True, psi_kill_pct=40.0,
                         psi_kill_secs=1, sample_interval=3))
    # PSI критичен, но никто не растёт -> нет жертвы, нет реза
    flat = _m(50.0, growth={1: 0})
    assert ak.decide(flat, now=0.0) is None
    # как только виновник появился -> режем сразу (hold уже набран)
    assert ak.decide(_m(50.0), now=3.0).pid == 1
```

- [ ] **Step 2: Запустить — убедиться, что падает**

Run: `python -m pytest tests/test_killer.py -v`
Expected: FAIL (ModuleNotFoundError: `vitals.killer`)

- [ ] **Step 3: Реализация — create `vitals/killer.py`**

```python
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
    best_g = floor_growth
    for p in candidates:
        if not p.mine or p.pid in exclude_pids:
            continue
        if p.name in protect:
            continue
        if p.rss < floor_rss:
            continue
        g = growth.get(p.pid, 0)
        if g >= best_g:
            best, best_g = p, g
    return best


class AutoKiller:
    """Решает, когда и кого авто-killить. Кооулдаун и удержание PSI внутри."""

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
        self._hold += 1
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
```

- [ ] **Step 4: Запустить — убедиться, что проходит**

Run: `python -m pytest tests/test_killer.py -v`
Expected: PASS (все)

- [ ] **Step 5: Коммит**

```bash
git add vitals/killer.py tests/test_killer.py
git commit -m "feat(killer): выбор раскачивающего лодку + AutoKiller (PSI-hold, cooldown)"
```

---

## Task 5: Identify — человекочитаемый ярлык процесса

**Files:**
- Create: `vitals/identify.py`
- Test: `tests/test_identify.py` (create)

- [ ] **Step 1: Написать падающий тест**

Create `tests/test_identify.py`:

```python
"""Тесты формата ярлыка процесса (чистая часть, без чтения /proc)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vitals.identify import format_label


def test_chromium_renderer_with_file():
    cmdline = ["/opt/google/chrome/chrome", "--type=renderer",
               "--field-trial=x", "file:///home/u/frontest/index.html"]
    label = format_label("chrome", cmdline, parent_name="google-chrome")
    assert "renderer" in label
    assert "frontest/index.html" in label
    assert "google-chrome" in label


def test_renderer_without_url_uses_parent_and_type():
    cmdline = ["chrome", "--type=gpu-process"]
    label = format_label("chrome", cmdline, parent_name="google-chrome")
    assert "gpu-process" in label and "google-chrome" in label


def test_plain_process_returns_name_and_pid_friendly():
    label = format_label("python3", ["python3", "train.py"], parent_name="bash")
    assert "python3" in label


def test_empty_cmdline_falls_back_to_name():
    assert format_label("weirdproc", [], parent_name=None) == "weirdproc"
```

- [ ] **Step 2: Запустить — убедиться, что падает**

Run: `python -m pytest tests/test_identify.py -v`
Expected: FAIL (ModuleNotFoundError: `vitals.identify`)

- [ ] **Step 3: Реализация — create `vitals/identify.py`**

```python
"""Identify — превращаем безликий процесс (chrome/«file:// Content») в ярлык.

format_label — чистая функция (тестируема). label_for — тонкая обёртка,
читающая /proc/<pid>/cmdline и родителя.
"""
from __future__ import annotations

import os

_CHROMISH = ("chrome", "chromium", "electron", "msedge", "brave", "opera")


def _url_hint(cmdline: list[str]) -> str | None:
    for tok in cmdline:
        if tok.startswith(("file://", "http://", "https://")):
            # укоротить до «хвоста» пути, чтобы влезало в нотификацию
            tail = tok.split("://", 1)[-1]
            return "/".join(tail.rstrip("/").split("/")[-2:]) or tail
        if tok.endswith((".html", ".htm")):
            return "/".join(tok.rstrip("/").split("/")[-2:])
    return None


def format_label(name: str, cmdline: list[str], parent_name: str | None) -> str:
    """Человекочитаемый ярлык процесса."""
    if not cmdline:
        return name

    ctype = None
    for tok in cmdline:
        if tok.startswith("--type="):
            ctype = tok[len("--type="):]
            break

    is_chromish = any(c in name.lower() for c in _CHROMISH) or ctype is not None
    if is_chromish:
        head = parent_name or name
        kind = ctype or "process"
        hint = _url_hint(cmdline)
        return f"{head} → {kind}" + (f" ({hint})" if hint else "")

    return name


def label_for(pid: int, name: str) -> str:
    """Ярлык по живому pid: читает cmdline и имя родителя из /proc."""
    cmdline: list[str] = []
    parent_name: str | None = None
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            cmdline = [c.decode("utf-8", "replace")
                       for c in f.read().split(b"\x00") if c]
    except OSError:
        return name
    try:
        with open(f"/proc/{pid}/stat") as f:
            ppid = int(f.read().split(") ", 1)[1].split()[1])
        with open(f"/proc/{ppid}/comm") as f:
            parent_name = f.read().strip()
    except (OSError, IndexError, ValueError):
        parent_name = None
    return format_label(name, cmdline, parent_name)
```

- [ ] **Step 4: Запустить — убедиться, что проходит**

Run: `python -m pytest tests/test_identify.py -v`
Expected: PASS (4 passed)

- [ ] **Step 5: Коммит**

```bash
git add vitals/identify.py tests/test_identify.py
git commit -m "feat(identify): человекочитаемый ярлык процесса по cmdline+родителю"
```

---

## Task 6: Notify — одна удерживаемая всплывашка с фоллбэками

**Files:**
- Modify: `vitals/notify.py`
- Test: `tests/test_notify.py` (create)

- [ ] **Step 1: Написать падающий тест (чистая сборка аргументов notify-send)**

Create `tests/test_notify.py`:

```python
"""Тесты сборки аргументов notify-send для фоллбэк-бэкенда."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vitals.notify import build_send_args


def test_first_call_has_print_id_no_replace():
    args = build_send_args("T", "B", urgent=False, replace_id=None)
    assert "-p" in args and "-r" not in args
    assert args[-2:] == ["T", "B"]
    assert "normal" in args


def test_urgent_is_critical():
    args = build_send_args("T", "B", urgent=True, replace_id=None)
    assert "critical" in args


def test_replace_id_present_on_update():
    args = build_send_args("T", "B", urgent=False, replace_id=7)
    i = args.index("-r")
    assert args[i + 1] == "7"
```

- [ ] **Step 2: Запустить — убедиться, что падает**

Run: `python -m pytest tests/test_notify.py -v`
Expected: FAIL (ImportError: `build_send_args`)

- [ ] **Step 3: Реализация в `vitals/notify.py`**

Оставить существующие `notify()` и `log_event()` без изменений (одноразовые сообщения и журнал ещё нужны). Добавить ниже:

```python
def build_send_args(title: str, body: str, urgent: bool, replace_id=None) -> list:
    """Аргументы notify-send для удерживаемой всплывашки (-p печатает id)."""
    args = ["notify-send", "-a", "vitals",
            "-u", "critical" if urgent else "normal", "-p"]
    if replace_id is not None:
        args += ["-r", str(replace_id)]
    args += [title, body]
    return args


class Notifier:
    """Одна удерживаемая всплывашка: update() обновляет на месте, close() гасит.

    Бэкенды по убыванию приоритета: gi Notify -> notify-send -r -> stateless.
    """

    def __init__(self, app_name: str = "vitals"):
        self._notif = None
        self._send_id = None
        self._Notify = None
        self._backend = "send"
        try:
            import gi
            gi.require_version("Notify", "0.7")
            from gi.repository import Notify
            Notify.init(app_name)
            self._Notify = Notify
            self._backend = "gi"
        except Exception:
            self._backend = "send"

    def update(self, title: str, body: str, urgent: bool = False) -> None:
        if self._backend == "gi":
            self._update_gi(title, body, urgent)
        else:
            self._update_send(title, body, urgent)

    def _update_gi(self, title, body, urgent) -> None:
        N = self._Notify
        try:
            if self._notif is None:
                self._notif = N.Notification.new(title, body, None)
            else:
                self._notif.update(title, body, None)
            self._notif.set_urgency(
                N.Urgency.CRITICAL if urgent else N.Urgency.NORMAL
            )
            self._notif.show()
        except Exception:
            pass

    def _update_send(self, title, body, urgent) -> None:
        import subprocess
        try:
            out = subprocess.run(
                build_send_args(title, body, urgent, self._send_id),
                capture_output=True, text=True,
            )
            sid = out.stdout.strip()
            if sid.isdigit():
                self._send_id = int(sid)
        except FileNotFoundError:
            pass

    def close(self) -> None:
        if self._backend == "gi" and self._notif is not None:
            try:
                self._notif.close()
            except Exception:
                pass
            self._notif = None
        self._send_id = None
```

- [ ] **Step 4: Запустить — убедиться, что проходит**

Run: `python -m pytest tests/test_notify.py -v`
Expected: PASS (3 passed)

- [ ] **Step 5: Коммит**

```bash
git add vitals/notify.py tests/test_notify.py
git commit -m "feat(notify): Notifier — одна живая всплывашка с фоллбэками"
```

---

## Task 7: Tray — интеграция авто-kill, живая всплывашка, тумблер, ярлык жертвы

**Files:**
- Modify: `vitals/tray.py`

Этот таск — проводка уже готовых и оттестированных кусков в GTK-цикл. Юнит-теста GTK нет; проверка — ручной запуск (шаги 6–8).

- [ ] **Step 1: Импорты и инициализация состояния**

В `vitals/tray.py` заменить строку импорта нотификаций:

```python
from .notify import log_event, notify
```

на:

```python
from .notify import Notifier, log_event, notify
```

Добавить импорты рядом с остальными `from .`:

```python
from .killer import AutoKiller
from .identify import label_for
```

В `App.__init__`, после `self.tracker = ProcessTracker(cfg)`, добавить:

```python
        self.autokiller = AutoKiller(cfg)
        self.notifier = Notifier()
        self._last_body: str | None = None
        self._last_rank: int | None = None
```

- [ ] **Step 2: Тумблер auto_kill в меню**

В `_build_menu`, сразу после блока `self.mute_item` (перед `logitem`), добавить:

```python
        self.autokill_item = Gtk.CheckMenuItem(label="Авто-kill при предсмертном (PSI)")
        self.autokill_item.set_active(self.cfg.auto_kill)
        self.autokill_item.connect("toggled", self._on_toggle_autokill)
        menu.append(self.autokill_item)
```

Добавить обработчик рядом с `_on_toggle_mute`:

```python
    def _on_toggle_autokill(self, widget) -> None:
        self.cfg.auto_kill = widget.get_active()
        save_config(self.cfg)
        log_event(f"auto_kill -> {self.cfg.auto_kill}")
```

- [ ] **Step 3: Обобщить `_kill` (ярлык, grace из конфига, метка AUTO)**

Заменить метод `_kill` целиком на:

```python
    def _kill(self, pid: int, name: str, auto: bool = False) -> None:
        label = label_for(pid, name)
        tag = "AUTO-KILL" if auto else "KILL"
        try:
            os.kill(pid, signal.SIGTERM)
            log_event(f"{tag} SIGTERM {label} ({pid})")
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
```

Обновить ручной вызов в `_on_kill_row` (последняя строка) — сигнатура совместима, менять не нужно: `self._kill(pid, name)`.

- [ ] **Step 4: Переписать хвост `tick` — авто-kill + живая всплывашка**

Заменить в `tick` блок начиная с `muted = ...` и до `self.state = new_state` (строки ~185–206) на:

```python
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
            self._kill(victim.pid, victim.name, auto=True)

        # --- одна живая всплывашка ---
        if rank >= 1 and not muted:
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
```

- [ ] **Step 5: Прогнать весь юнит-набор (регрессий нет)**

Run: `python -m pytest tests/ -v`
Expected: PASS (все таски 1–6)

- [ ] **Step 6: Дымовой запуск трея**

Run: `python run.py &` (или `python -m vitals`)
Ожидаемо: иконка в трее зелёная, в меню появился пункт «Авто-kill при предсмертном (PSI)», лог пишет `vitals started`. Кликнуть тумблер — в логе `auto_kill -> True/False`, в `~/.config/vitals/config.toml` поле обновилось.

- [ ] **Step 7: Проверить живую всплывашку (одна, не стопка)**

Run: `python -m vitals --simulate yellow` затем в другом терминале `python -m vitals --simulate red` — наблюдать, что всплывашка обновляется на месте, а не плодит новые. (Либо временно понизить `psi_kill_pct`/пороги в конфиге и нагрузить память.)
Ожидаемо: при смене состояния popup один и обновляется; при возврате в green — гаснет.

- [ ] **Step 8: Коммит**

```bash
git add vitals/tray.py
git commit -m "feat(tray): авто-kill в tick, одна живая всплывашка, тумблер auto_kill, ярлык жертвы"
```

---

## Task 8: `--once` показывает PSI

**Files:**
- Modify: `vitals/__main__.py`

- [ ] **Step 1: Реализация**

В `run_once`, после строки `print(f"swap-out : ...")`, добавить:

```python
    psi = m.get("mem_psi_full10")
    if psi is not None:
        print(f"PSI full : {psi:.1f}%  (some {m.get('mem_psi_some10', 0.0):.1f}%)")
    else:
        print("PSI full : недоступен")
```

- [ ] **Step 2: Проверка**

Run: `python -m vitals --once`
Expected: в выводе строка `PSI full : N.N%` (на ядре с PSI) или `недоступен`.

- [ ] **Step 3: Коммит**

```bash
git add vitals/__main__.py
git commit -m "feat(cli): показывать PSI full/some в --once"
```

---

## Self-review (выполнено при написании плана)

**Покрытие спека:**
- §1 PSI-триггер → Task 2 (чтение/парс) + Task 4 (`AutoKiller.decide`, удержание).
- §2 выбор «раскачивающего лодку» + фоллбэк → Task 3 (growth) + Task 4 (`choose_victim`, `test_none_when_nobody_grows`).
- §3 предохранители (auto_kill, mine, protect_names, min_rss, TERM→grace→KILL, cooldown, лог) → Task 1 (поля) + Task 4 (фильтры/cooldown) + Task 7 (`_kill` grace+лог, тумблер).
- §4 идентификация жертвы → Task 5 + проводка в Task 7 `_kill`.
- §5 одна живая всплывашка → Task 6 (`Notifier`) + Task 7 (lifecycle update/close, анти-спам по `_last_body`).
- Раскладка/конфиг/тесты/риски → Tasks 1–8 + явный список тестов.

**Плейсхолдеры:** нет TBD/TODO; весь код приведён. Единственная упорядоченная зависимость отмечена явно (Task 2 ссылается на `growth_by_pid` из Task 3 — указано в шаге).

**Согласованность типов:** `mem_psi_full10`/`mem_psi_some10`, `tracked`, `growth` (dict pid→int) одинаковы в sampler/evaluator/killer; `choose_victim(candidates, growth, cfg, exclude_pids)` и `AutoKiller.decide(m, now)` совпадают между killer.py и тестами; `Notifier.update/close`, `build_send_args(...)`, `format_label(name, cmdline, parent_name)`, `label_for(pid, name)` — сигнатуры согласованы между реализацией, тестами и проводкой в tray.
