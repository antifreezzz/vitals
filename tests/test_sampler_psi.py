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
