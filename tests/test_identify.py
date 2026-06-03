"""Тесты формата ярлыка процесса (чистая часть, без чтения /proc)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vitals.identify import format_label


def test_chromium_renderer_with_file():
    cmdline = ["/opt/google/chrome/chrome", "--type=renderer",
               "--field-trial=x", "file:///home/u/frontest/index.html"]
    label = format_label("chrome", cmdline, parent_name="google-chrome")
    assert "renderer" in label
    assert "frontest/index.html" in label
    assert "google-chrome" in label


def test_renderer_without_url_uses_parent_and_type():
    cmdline = ["chrome", "--type=gpu-process"]
    label = format_label("chrome", cmdline, parent_name="google-chrome")
    assert "gpu-process" in label and "google-chrome" in label


def test_plain_process_returns_name_and_pid_friendly():
    label = format_label("python3", ["python3", "train.py"], parent_name="bash")
    assert "python3" in label


def test_empty_cmdline_falls_back_to_name():
    assert format_label("weirdproc", [], parent_name=None) == "weirdproc"
