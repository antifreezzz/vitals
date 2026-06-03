"""ProcessTracker — детект резких спайков RSS по PID (без повторных алертов)."""
from __future__ import annotations

import time
from collections import defaultdict, deque

from .config import Config, GB


class ProcessTracker:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.hist: dict[int, deque] = defaultdict(deque)
        self.alerted: set[int] = set()
        self._clock = time.monotonic

    def update(self, procs) -> list[dict]:
        now = self._clock()
        seen = set()
        spikes = []
        for p in procs:
            seen.add(p.pid)
            h = self.hist[p.pid]
            h.append((now, p.rss))
            while h and now - h[0][0] > self.cfg.spike_window:
                h.popleft()
            floor = min(r for _, r in h)
            growth = p.rss - floor
            if growth >= self.cfg.spike_gb * GB:
                if p.pid not in self.alerted:
                    self.alerted.add(p.pid)
                    spikes.append({
                        "pid": p.pid,
                        "name": p.name,
                        "from_gb": floor / GB,
                        "to_gb": p.rss / GB,
                    })
            elif growth < self.cfg.spike_gb * GB / 2:
                self.alerted.discard(p.pid)  # сдулся — можно алертить снова
        for pid in list(self.hist):
            if pid not in seen:
                del self.hist[pid]
                self.alerted.discard(pid)
        return spikes

    def growth_by_pid(self) -> dict[int, int]:
        """Рост RSS за окно по каждому pid: текущий rss − минимум в окне."""
        out: dict[int, int] = {}
        for pid, h in self.hist.items():
            if not h:
                continue
            floor = min(r for _, r in h)
            out[pid] = h[-1][1] - floor
        return out
