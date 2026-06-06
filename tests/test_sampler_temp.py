"""Тесты выбора самого горячего сенсора (как psutil.sensors_temperatures)."""
import os
import sys
from collections import namedtuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vitals.sampler import hottest_sensor

# структура как у psutil: dict[chip] -> [shwtemp(label, current, high, critical)]
shwtemp = namedtuple("shwtemp", ["label", "current", "high", "critical"])

TEMPS = {
    "k10temp": [shwtemp("Tctl", 62.0, 70.0, 95.0)],
    "amdgpu": [shwtemp("edge", 71.0, None, 100.0)],
    "nvme": [shwtemp("Composite", 45.0, 70.0, 85.0)],
}


def test_hottest_overall():
    c, label = hottest_sensor(TEMPS)
    assert c == 71.0
    assert "amdgpu" in label


def test_hottest_respects_chip_filter():
    c, label = hottest_sensor(TEMPS, chips=["k10temp"])
    assert c == 62.0
    assert "k10temp" in label


def test_empty_returns_none():
    assert hottest_sensor({}) is None


def test_filter_excludes_everything_returns_none():
    assert hottest_sensor(TEMPS, chips=["doesnotexist"]) is None


def test_ignores_entries_without_current():
    temps = {"chipx": [shwtemp("a", None, None, None),
                       shwtemp("b", 50.0, None, None)]}
    c, label = hottest_sensor(temps)
    assert c == 50.0
