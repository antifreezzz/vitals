"""Тесты ProcessTracker — детект спайков без повторных алертов."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vitals.config import Config, GB
from vitals.tracker import ProcessTracker


class P:
    def __init__(self, pid, name, rss):
        self.pid, self.name, self.rss = pid, name, rss


def test_detects_spike_once():
    tr = ProcessTracker(Config(spike_gb=4.0, spike_window=30))
    assert tr.update([P(100, "hog", int(0.4 * GB))]) == []
    sp = tr.update([P(100, "hog", int(10 * GB))])
    assert len(sp) == 1 and sp[0]["name"] == "hog"
    assert tr.update([P(100, "hog", int(10 * GB))]) == []  # не повторяет


def test_small_growth_no_spike():
    tr = ProcessTracker(Config(spike_gb=4.0))
    tr.update([P(1, "x", int(1 * GB))])
    assert tr.update([P(1, "x", int(2 * GB))]) == []


def test_realert_after_deflate():
    tr = ProcessTracker(Config(spike_gb=4.0, spike_window=999))
    tr.update([P(1, "hog", int(0.4 * GB))])
    assert len(tr.update([P(1, "hog", int(10 * GB))])) == 1
    # сдулся ниже floor+spike/2 -> снимаем флаг
    tr.update([P(1, "hog", int(0.4 * GB))])
    # снова прыгнул -> снова алерт
    assert len(tr.update([P(1, "hog", int(10 * GB))])) == 1


def test_forgets_dead_pid():
    tr = ProcessTracker(Config())
    tr.update([P(1, "x", int(1 * GB))])
    tr.update([])  # процесс исчез
    assert 1 not in tr.hist
