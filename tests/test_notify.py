"""Тесты сборки аргументов notify-send для фоллбэк-бэкенда."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vitals.notify import build_send_args


def test_first_call_has_print_id_no_replace():
    args = build_send_args("T", "B", urgent=False, replace_id=None)
    assert "-p" in args and "-r" not in args
    assert args[-2:] == ["T", "B"]
    assert "normal" in args


def test_urgent_is_critical():
    args = build_send_args("T", "B", urgent=True, replace_id=None)
    assert "critical" in args


def test_replace_id_present_on_update():
    args = build_send_args("T", "B", urgent=False, replace_id=7)
    i = args.index("-r")
    assert args[i + 1] == "7"
