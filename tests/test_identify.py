"""Тесты формата ярлыка процесса (чистая часть, без чтения /proc)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vitals.identify import format_label, _looks_uninformative, _app_from_path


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


def test_chromish_main_process_without_type_stays_name():
    # главный процесс chrome (без --type=) НЕ должен превращаться в «… → process»
    label = format_label("chrome", ["/opt/google/chrome/chrome"], parent_name="systemd")
    assert label == "chrome"


def test_empty_cmdline_falls_back_to_name():
    assert format_label("weirdproc", [], parent_name=None) == "weirdproc"


# --- безликие/версионные имена -> апп из пути исполняемого файла ---

def test_version_named_process_derives_app_from_exe_path():
    # ровно кейс claude: comm = номер версии, путь .../claude/versions/2.1.161
    exe = "/home/u/.local/share/claude/versions/2.1.161"
    label = format_label("2.1.161", [exe, "--flag"], parent_name="node", exe=exe)
    assert "claude" in label and "2.1.161" in label


def test_app_from_path_skips_generic_dirs():
    assert _app_from_path("/opt/SomeApp/bin/1.2.3") == "SomeApp"
    assert _app_from_path("/home/u/.local/share/claude/versions/2.1.161") == "claude"


def test_app_from_path_none_when_all_generic():
    assert _app_from_path("/usr/bin/1.2.3") is None


def test_app_from_path_skips_username_after_home():
    # бинарь прямо в домашней папке -> не выдаём имя юзера за приложение
    assert _app_from_path("/home/antifreezzz/2.1.161") is None
    assert _app_from_path("/Users/bob/3.0.0") is None


def test_looks_uninformative():
    assert _looks_uninformative("2.1.161")
    assert _looks_uninformative("v3.0.0")
    assert _looks_uninformative("1.2-3")
    assert not _looks_uninformative("python3")
    assert not _looks_uninformative("firefox")
    assert not _looks_uninformative("v8")    # одиночный токен без разделителя
    assert not _looks_uninformative("161")
    assert not _looks_uninformative("i3")


def test_version_named_without_useful_path_stays_name():
    label = format_label("1.2.3", ["/usr/bin/1.2.3"], parent_name=None,
                         exe="/usr/bin/1.2.3")
    assert label == "1.2.3"


def test_exe_arg_preferred_over_cmdline_zero():
    # argv[0] подменён на безликое, но реальный exe из /proc даёт апп
    label = format_label("2.1.161", ["custom-argv0"], parent_name=None,
                         exe="/home/u/.local/share/claude/versions/2.1.161")
    assert "claude" in label
