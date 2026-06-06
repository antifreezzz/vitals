"""Юнит-тесты чистой логики evaluate() — пороги, гистерезис, VRAM."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vitals.config import Config
from vitals.evaluator import evaluate, free_zone, high_zone


def m(**over):
    base = {
        "mem_avail_pct": 60.0, "mem_avail_gb": 18.0, "swap_out_rate": 0.0,
        "load1": 1.0, "ncpu": 12, "spikes": [],
        "biggest_name": "firefox", "biggest_pct": 5.0, "top": [],
    }
    base.update(over)
    return base


def test_green_idle():
    assert evaluate(m(), "green", Config())[0] == "green"


def test_yellow_low_ram():
    assert evaluate(m(mem_avail_pct=20.0), "green", Config())[0] == "yellow"


def test_red_critical_ram():
    assert evaluate(m(mem_avail_pct=8.0), "green", Config())[0] == "red"


def test_red_spike():
    s = [{"pid": 1, "name": "hog", "from_gb": 0.4, "to_gb": 18.0}]
    state, reasons = evaluate(m(spikes=s), "green", Config())
    assert state == "red" and any("hog" in r for r in reasons)


def test_red_single_hog():
    assert evaluate(m(biggest_name="hog", biggest_pct=55.0), "green", Config())[0] == "red"


def test_red_swap_storm():
    assert evaluate(m(swap_out_rate=40.0), "green", Config())[0] == "red"


def test_yellow_high_load():
    assert evaluate(m(load1=30.0), "green", Config())[0] == "yellow"


def test_vram_yellow():
    assert evaluate(m(vram_free_pct=15.0), "green", Config())[0] == "yellow"


def test_vram_red():
    state, reasons = evaluate(m(vram_free_pct=5.0), "green", Config())
    assert state == "red" and any("VRAM" in r for r in reasons)


def test_vram_absent_is_ignored():
    # нет ключа vram_free_pct -> VRAM не влияет
    assert evaluate(m(), "green", Config())[0] == "green"


def test_hysteresis_stays_red_in_margin():
    assert evaluate(m(mem_avail_pct=14.0), "red", Config())[0] == "red"


def test_hysteresis_leaves_red_above_exit():
    assert evaluate(m(mem_avail_pct=20.0), "red", Config())[0] == "yellow"


def test_red_psi_stall():
    state, reasons = evaluate(m(mem_psi_full10=50.0), "green", Config())
    assert state == "red" and any("PSI" in r for r in reasons)


def test_psi_below_threshold_ignored():
    assert evaluate(m(mem_psi_full10=10.0), "green", Config())[0] == "green"


def test_psi_absent_ignored():
    # нет ключа mem_psi_full10 -> PSI не влияет
    assert evaluate(m(), "green", Config())[0] == "green"


def test_disk_yellow():
    assert evaluate(m(disk_free_pct=8.0), "green", Config())[0] == "yellow"


def test_disk_red():
    state, reasons = evaluate(m(disk_free_pct=3.0), "green", Config())
    assert state == "red" and any("Disk" in r for r in reasons)


def test_disk_absent_is_ignored():
    # нет ключа disk_free_pct -> диск не влияет
    assert evaluate(m(), "green", Config())[0] == "green"


def test_temp_yellow():
    state, reasons = evaluate(
        m(temp_max_c=88.0, temp_label="k10temp"), "green", Config())
    assert state == "yellow" and any("88" in r for r in reasons)


def test_temp_red():
    state, reasons = evaluate(
        m(temp_max_c=97.0, temp_label="k10temp"), "green", Config())
    assert state == "red" and any("k10temp" in r for r in reasons)


def test_temp_absent_is_ignored():
    assert evaluate(m(), "green", Config())[0] == "green"


def test_free_zone_boundaries():
    assert free_zone(50.0, 10.0, 5.0) == "green"
    assert free_zone(10.0, 10.0, 5.0) == "green"   # на пороге не хуже
    assert free_zone(9.9, 10.0, 5.0) == "yellow"
    assert free_zone(5.0, 10.0, 5.0) == "yellow"
    assert free_zone(4.9, 10.0, 5.0) == "red"


def test_high_zone_boundaries():
    assert high_zone(70.0, 85.0, 95.0) == "green"
    assert high_zone(84.9, 85.0, 95.0) == "green"
    assert high_zone(85.0, 85.0, 95.0) == "yellow"
    assert high_zone(94.9, 85.0, 95.0) == "yellow"
    assert high_zone(95.0, 85.0, 95.0) == "red"
