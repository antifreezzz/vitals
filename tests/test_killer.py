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


def test_tie_break_prefers_larger_rss():
    # равный рост -> режем больший по RSS (он сильнее давит)
    cands = [P(1, "big", int(9 * GB)), P(2, "small", int(3 * GB))]
    growth = {1: int(5 * GB), 2: int(5 * GB)}
    v = choose_victim(cands, growth, _cfg())
    assert v.pid == 1


def test_growth_exactly_at_floor_is_eligible():
    cands = [P(1, "edge", int(4 * GB))]
    growth = {1: int(1 * GB)}  # ровно kill_min_growth_gb=1.0
    v = choose_victim(cands, growth, _cfg())
    assert v is not None and v.pid == 1


def test_hold_capped_at_need():
    ak = AutoKiller(_cfg(auto_kill=True, psi_kill_pct=40.0,
                         psi_kill_secs=6, sample_interval=3))  # need=2
    # PSI высок, но виновника нет -> hold не должен расти выше need
    flat = dict(mem_psi_full10=50.0, tracked=[P(1, "x", int(8 * GB))],
                growth={1: 0})
    for i in range(10):
        ak.decide(flat, now=float(i))
    assert ak._hold <= ak._need()
