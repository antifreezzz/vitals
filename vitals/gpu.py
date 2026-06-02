"""VRAM через DRM fdinfo — без root.

На дискретной Intel-видеокарте (драйвер i915) каждый GPU-клиент пишет в
/proc/<pid>/fdinfo/<fd> строку drm-resident-local0 = резидентная
device-local память (VRAM). Один клиент дублирует цифры на всех своих
fd, поэтому дедупим по drm-client-id. Сумма по уникальным клиентам = VRAM used.

Total VRAM берём из prefetchable PCI BAR карты (например, 16 ГБ).
"""
from __future__ import annotations

import os

from .config import Config, GB

_UNITS = {"B": 1, "KiB": 1024, "MiB": 1024 ** 2, "GiB": 1024 ** 3, "TiB": 1024 ** 4}


def parse_fdinfo(text: str) -> dict:
    d = {}
    for line in text.splitlines():
        k, sep, v = line.partition(":")
        if sep:
            d[k.strip()] = v.strip()
    return d


def to_bytes(val: str) -> int:
    if not val:
        return 0
    parts = val.split()
    try:
        n = float(parts[0])
    except ValueError:
        return 0
    unit = parts[1] if len(parts) > 1 else "B"
    return int(n * _UNITS.get(unit, 1))


def _pci_mem_total(pdev: str) -> int:
    """Максимальный MEM BAR устройства = ёмкость VRAM."""
    path = f"/sys/bus/pci/devices/{pdev}/resource"
    best = 0
    try:
        with open(path) as f:
            for line in f:
                cols = line.split()
                if len(cols) < 3:
                    continue
                start = int(cols[0], 16)
                end = int(cols[1], 16)
                flags = int(cols[2], 16)
                if flags & 0x200 and end > start:  # IORESOURCE_MEM
                    best = max(best, end - start + 1)
    except OSError:
        pass
    return best


def gpu_usage(cfg: Config) -> dict | None:
    """{used_gb, total_gb, free_pct, top:[(name, gb)]} или None если GPU не виден."""
    clients: dict[str, tuple[int, int]] = {}  # client_id -> (pid, resident_bytes)
    pdev = None

    for pid_name in os.listdir("/proc"):
        if not pid_name.isdigit():
            continue
        fddir = f"/proc/{pid_name}/fdinfo"
        try:
            fds = os.listdir(fddir)
        except OSError:
            continue  # чужой/исчезнувший процесс
        for fd in fds:
            try:
                target = os.readlink(f"/proc/{pid_name}/fd/{fd}")
            except OSError:
                continue
            if not target.startswith("/dev/dri/"):
                continue
            try:
                with open(f"{fddir}/{fd}") as f:
                    info = parse_fdinfo(f.read())
            except OSError:
                continue
            cid = info.get("drm-client-id")
            if cid is None:
                continue
            if pdev is None:
                pdev = info.get("drm-pdev")
            res = to_bytes(info.get("drm-resident-local0", "0"))
            key = f"{pid_name}:{cid}"
            prev = clients.get(key, (int(pid_name), 0))
            clients[key] = (int(pid_name), max(prev[1], res))

    if not clients:
        return None

    used = sum(r for _, r in clients.values())

    # total
    if cfg.vram_total_gb > 0:
        total = int(cfg.vram_total_gb * GB)
    else:
        total = _pci_mem_total(pdev) if pdev else 0
    if total <= 0:
        total = used  # деградация: хотя бы относительные цифры

    # агрегат по pid -> имя
    per_pid: dict[int, int] = {}
    for pid, r in clients.values():
        per_pid[pid] = per_pid.get(pid, 0) + r
    top = []
    for pid, r in sorted(per_pid.items(), key=lambda x: x[1], reverse=True)[:3]:
        try:
            with open(f"/proc/{pid}/comm") as f:
                name = f.read().strip()
        except OSError:
            name = str(pid)
        top.append((name, r / GB))

    free_pct = (total - used) / total * 100 if total else 0.0
    return {
        "used_gb": used / GB,
        "total_gb": total / GB,
        "free_pct": free_pct,
        "top": top,
    }
