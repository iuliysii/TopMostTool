"""审计修复回归测试（P0/P1）。"""
import sys

import pytest

from config.config_manager import AppConfig, validate_hotkey


@pytest.mark.parametrize("hotkey", [
    "ctrl+space", "ctrl+f9", "ctrl+alt+t", "win+t", "alt+f1",
])
def test_valid_hotkeys(hotkey):
    assert validate_hotkey(hotkey)


@pytest.mark.parametrize("hotkey", [
    "alt+f4", "f4+alt", "ctrl+c", "ctrl+v", "shift+t", "t",
    "ctrl+ctrl+t", "ctrl+space+x", "ctrl+", "", "ctrl+alt+delete",
    123, None, ["ctrl+space"],
])
def test_invalid_hotkeys(hotkey):
    assert not validate_hotkey(hotkey)


def test_config_bad_types_fall_back_to_defaults():
    cfg = AppConfig.from_dict({
        "hotkey": 123,
        "notify_on_topmost": "yes",
        "autostart": 1,
        "language": ["en"],
        "version": 1.2,
    })
    assert cfg.hotkey == "ctrl+space"
    assert cfg.notify_on_topmost is True
    assert cfg.autostart is False
    assert cfg.language == "zh_CN"


def test_config_reserved_hotkey_reset():
    assert AppConfig(hotkey="alt+f4").hotkey == "ctrl+space"
    assert AppConfig(hotkey="ctrl+c").hotkey == "ctrl+space"


def test_i18n_default_language_dialog_not_keys():
    """默认中文时 init 必须真的加载翻译（旧 set_language 提前返回的 bug）。"""
    import core.i18n as i18n
    i18n._translations = {}
    i18n._current_lang = "zh_CN"
    i18n.init("zh_CN")
    assert i18n.t("settings.title") != "settings.title"
    assert i18n.t("notifications.unsupported_macos") != "notifications.unsupported_macos"


def test_i18n_set_language_loads_when_empty():
    import core.i18n as i18n
    i18n._translations = {}
    i18n._current_lang = "zh_CN"
    assert i18n.set_language("zh_CN")
    assert i18n.t("settings.title") != "settings.title"


def test_app_state_prune_and_pid():
    from core.app_state import AppState, reset_state
    reset_state()
    state = AppState()
    state.add_hwnd(100, pid=111)
    state.add_hwnd(200, pid=222)
    assert state.is_managed(100)
    removed = state.prune(lambda hwnd, pid: hwnd == 100 and pid == 111)
    assert removed == [200]
    assert state.managed == {100: 111}
    reset_state()


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX flock path")
def test_single_instance_lock():
    from core import single_instance
    assert single_instance.acquire()
    # 同进程 flock 是 per-fd 的，第二个 fd 应拿不到锁
    import fcntl, os
    fd = os.open(single_instance._LOCK_FILE, os.O_RDWR)
    with pytest.raises(OSError):
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    os.close(fd)
    single_instance.release()
    lock_path = single_instance._LOCK_FILE
    assert lock_path != os.path.join(__import__("tempfile").gettempdir(), "topmost-tool.lock")
    assert lock_path.endswith("topmost-tool.lock") or os.path.basename(lock_path).startswith("topmost-tool-")


def test_wheel_includes_entry_and_resources():
    """pyproject 必须声明 py-modules 与 locales/assets 数据。"""
    import pathlib
    text = pathlib.Path(__file__).parent.parent.joinpath("pyproject.toml").read_text(encoding="utf-8")
    assert 'py-modules = ["topmost_tool", "main"]' in text
    assert '"locales"' in text and '"assets"' in text
    assert "sys_platform == 'win32'" in text


def test_ci_bundles_assets_and_version_file():
    """CI 打包必须带 assets（托盘图标）且 Windows 带 version-file，
    否则 Release 包托盘只能显示手绘兜底图标、exe 无版本信息。"""
    import pathlib
    root = pathlib.Path(__file__).parent.parent
    ci = root.joinpath(".github/workflows/ci.yml").read_text(encoding="utf-8")
    assert ci.count('--add-data "assets;assets"') == 1  # Windows
    assert ci.count('--add-data "assets:assets"') == 2  # macOS + Linux
    assert "--version-file version_info.txt" in ci
    assert root.joinpath("assets/icon.png").exists()
    tray = root.joinpath("ui/tray_app.py").read_text(encoding="utf-8")
    assert '"icon.png"' in tray  # 回退到正式图标
