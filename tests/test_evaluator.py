"""Юнит-тесты чистой логики evaluate() — пороги, гистерезис, VRAM."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vitals.config import Config
from vitals.evaluator import evaluate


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
