# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

`vitals` — лёгкий трей-монитор давления ресурсов на Linux/X11 (RAM, VRAM, swap,
load, диск, температуры, PSI). Цель: увидеть беду до фриза и убить процесс-виновника из трея/авто-killом.
Чистый системный Python 3 + psutil + GTK3/AyatanaAppIndicator3, без virtualenv.

## Commands

```bash
python3 run.py                      # трей-демон
python3 run.py --once               # один снапшот в stdout (без GTK)
python3 run.py --simulate red       # форсить цвет иконки для проверки
python3 run.py --install-autostart  # положить .desktop в ~/.config/autostart
python3 -m vitals --once            # то же через модуль

python3 -m pytest tests/ -q                 # все тесты (~61, доли секунды)
python3 -m pytest tests/test_killer.py -q   # один файл
python3 -m pytest tests/test_killer.py::test_name -q   # один тест
for t in tests/test_*.py; do python3 "$t"; done        # без pytest
```

Все тестовые файлы запускаются и как скрипты, и под pytest.

## Architecture

Один поток, событийный цикл GTK. `App.tick()` (`tray.py`) вызывается раз в
`sample_interval` секунд и оркестрирует всё:

```
Sampler.sample(tracker) ──► m: dict (сырые метрики)
   ├─ gpu.gpu_usage()  добавляет vram_free_pct
   ├─ evaluate(m, prev_state, cfg) ──► (state, reasons)   # цвет иконки + причины
   └─ AutoKiller.decide(m) ──► victim | None              # кого авто-killить
```

Ключевой инвариант разделения: **вся логика-решение — чистые функции без GTK**,
чтобы юнит-тестить изолированно. GTK живёт только в `tray.py` (+ ленивый импорт
в `__main__.main()`). Соответственно:

- `evaluator.evaluate()` — метрики + прошлое состояние → `(state, reasons)`.
  Гистерезис: пороги входа/выхода разные (`ram_red_exit_pct` и т.п.), prev_state
  выбирает какой применить. Уровень только повышается (`max`), red перетирает всё.
- `killer.choose_victim()` — чистый выбор жертвы; `killer.AutoKiller` —
  стейтфул-обёртка, держит удержание PSI (`psi_kill_secs`) и cooldown.
- Sampler/tracker/gpu/identify — сбор данных, тоже без GTK.

### Поток данных `m: dict`

`Sampler.sample()` — единственный источник `m`; ключи: `mem_avail_pct/_gb`,
`swap_out_rate`, `mem_psi_full10`/`_some10` (из `/proc/pressure/memory`, может
быть `None` на старом ядре), `load1`, `ncpu`, `disk_free_pct/_gb` (`None` если
выкл/ошибка), `temp_max_c`/`temp_label` (`None` если нет сенсоров), `spikes`,
`biggest_name/_pct`, `top` (для меню), `tracked` + `growth` (для авто-kill).
`vram_free_pct` дописывается в `tick()`/`run_once()` после, не самим сэмплером.

`evaluate()` трактует отсутствие ключа метрики (через `.get()`) как «не влияет»
— так VRAM/PSI/disk/temp graceful-деградируют. Зоны метрик считает чистыми
`free_zone()` (ниже = хуже) и `high_zone()` (выше = хуже), их же переиспользует
меню для цветовой индикации.

### Подсистемы без root

- **VRAM** (`gpu.py`): сумма `drm-resident-local0` по DRM-клиентам из
  `/proc/<pid>/fdinfo/*`, дедуп по `drm-client-id` (клиент дублирует цифры на
  всех fd). Total — из самого большого MEM PCI BAR. Разрабатывалось на Intel
  i915, но работает на любом DRM-драйвере с per-client `local` памятью.
- **Спайки RSS** (`tracker.py`): окно `spike_window` сек по PID, алерт один раз
  на спайк (сбрасывается когда процесс «сдулся» до половины порога).
- **identify.py**: превращает безликое имя (`chrome`, `2.1.161`) в ярлык через
  `/proc/<pid>/cmdline`/`exe`/родителя. `format_label()` — чистая/тестируемая,
  `label_for()` — обёртка с I/O. Дёргается лениво (только для спайков, реальной
  «прожоры» и строк меню), не каждый тик на холостом ходу.

### Kill semantics

SIGTERM → ждать `kill_grace_secs` → SIGKILL (через `GLib.timeout_add`). Убиваем
только **свои** процессы (`mine`, по username). `protect_names` исключает
сессионные демоны из авто-kill; сам vitals защищён **по PID** в `killer.py`, а
не по имени (чтобы не запрещать убивать обычные python-прожоры). Авто-kill
требует `mem_psi_full10 ≥ psi_kill_pct` (именно **full**, не some) держащееся
`psi_kill_secs`, плюс жертва должна «раскачивать лодку»: рост ≥
`kill_min_growth_gb` за окно и RSS ≥ `kill_min_rss_gb`.

### Меню трея

Строится ОДИН раз в `_build_menu()`, обновляется на месте в `_update_menu()` —
если пересоздавать каждый тик, оно схлопывается у пользователя под рукой.
Тогглы (mute, auto_kill) пишутся в конфиг сразу при переключении.

## Config

`Config` — датакласс со всеми порогами (`config.py`). Сериализуется в
`~/.config/vitals/config.toml` при первом запуске с inline-комментариями. Менять
значения и перезапускать демон. **Чтобы поле попало в TOML и читалось обратно,
добавь его в список `_EDITABLE`** — `force_state` намеренно там нет (рантайм-онли).
Лог — `~/.config/vitals/vitals.log`.

## Conventions

- Язык: RU для докстрингов/комментариев, EN для кода и git (см. глобальный CLAUDE.md).
- TDD обязателен — тест до кода, даже на фикс. Новую логику-решение держать чистой
  и крыть юнит-тестом по образцу `test_evaluator.py`/`test_killer.py`.
- Без сторонних зависимостей сверх psutil + PyGObject; всё остальное — системные
  утилиты (`notify-send`, `xprop`, `xdg-open`), вызываемые через subprocess.
- Спецификации и планы фич лежат в `docs/superpowers/{specs,plans}/`.
