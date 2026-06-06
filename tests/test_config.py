"""Тесты конфига: новые поля авто-kill и сериализация list[str] в TOML."""
import os
import sys
import tomllib

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vitals.config import Config, render_toml, DEFAULT_PROTECT_NAMES


def test_defaults_present():
    c = Config()
    assert c.auto_kill is False
    assert c.psi_kill_pct == 40.0
    assert c.psi_kill_secs == 5
    assert c.kill_grace_secs == 5
    assert c.kill_cooldown_secs == 20
    assert c.kill_min_rss_gb == 1.0
    assert c.kill_min_growth_gb == 1.0
    assert c.protect_names == DEFAULT_PROTECT_NAMES


def test_protect_names_is_independent_copy():
    a, b = Config(), Config()
    a.protect_names.append("zzz")
    assert "zzz" not in b.protect_names  # не общий мутабельный дефолт


def test_render_toml_serializes_list_and_bool():
    text = render_toml(Config(protect_names=["foo", "bar"], auto_kill=True))
    data = tomllib.loads(text)
    assert data["protect_names"] == ["foo", "bar"]
    assert data["auto_kill"] is True
    assert data["psi_kill_pct"] == 40.0


def test_render_toml_escapes_special_chars_in_list():
    text = render_toml(Config(protect_names=['ok', 'we"ird', 'back\\slash']))
    data = tomllib.loads(text)  # must not raise
    assert data["protect_names"] == ['ok', 'we"ird', 'back\\slash']


def test_disk_and_temp_defaults():
    c = Config()
    assert c.monitor_disk is True
    assert c.disk_path == "/"
    assert c.disk_yellow_pct == 10.0
    assert c.disk_red_pct == 5.0
    assert c.monitor_temp is True
    assert c.temp_yellow_c == 85.0
    assert c.temp_red_c == 95.0
    assert c.temp_chips == []


def test_temp_chips_is_independent_copy():
    a, b = Config(), Config()
    a.temp_chips.append("k10temp")
    assert "k10temp" not in b.temp_chips  # не общий мутабельный дефолт


def test_render_toml_roundtrips_new_fields():
    text = render_toml(Config(disk_path="/data", disk_red_pct=3.0,
                              temp_chips=["k10temp", "amdgpu"]))
    data = tomllib.loads(text)
    assert data["disk_path"] == "/data"
    assert data["disk_red_pct"] == 3.0
    assert data["temp_chips"] == ["k10temp", "amdgpu"]
    assert data["temp_yellow_c"] == 85.0


def test_render_toml_empty_temp_chips():
    data = tomllib.loads(render_toml(Config()))  # must not raise
    assert data["temp_chips"] == []
