"""Тесты парсинга DRM fdinfo (на реальном сэмпле от драйвера i915)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vitals.gpu import parse_fdinfo, to_bytes

SAMPLE = """drm-driver:\ti915
drm-client-id:\t35
drm-pdev:\t0000:03:00.0
drm-total-local0:\t35652 KiB
drm-resident-local0:\t35652 KiB
drm-resident-system0:\t6424 KiB
drm-engine-render:\t573979900 ns
"""


def test_parse_basic():
    d = parse_fdinfo(SAMPLE)
    assert d["drm-driver"] == "i915"
    assert d["drm-client-id"] == "35"
    assert d["drm-resident-local0"] == "35652 KiB"


def test_to_bytes_units():
    assert to_bytes("35652 KiB") == 35652 * 1024
    assert to_bytes("12 MiB") == 12 * 1024 * 1024
    assert to_bytes("0") == 0
    assert to_bytes("") == 0
    assert to_bytes("2 GiB") == 2 * 1024 ** 3


def test_resident_local_extract():
    d = parse_fdinfo(SAMPLE)
    assert to_bytes(d["drm-resident-local0"]) == 35652 * 1024
