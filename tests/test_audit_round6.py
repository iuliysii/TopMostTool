"""第六轮审计回归测试：副屏任务栏、退出竞态、语言回退、热键校验、自启路径与 CI 超时。"""

import contextlib
import importlib
import os
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import config_manager
from core import i18n
from core.app_state import get_state, reset_state


@contextlib.contextmanager
def _load_module_with_stubs(module_name: str, stubs: dict):
    saved_modules = {name: sys.modules.get(name) for name in (*stubs.keys(), module_name)}
    parent_name, attr_name = module_name.rsplit(".", 1)
    parent_mod = sys.modules.get(parent_name)
    had_parent_attr = parent_mod is not None and hasattr(parent_mod, attr_name)
    saved_parent_attr = getattr(parent_mod, attr_name, None) if had_parent_attr else None

    sys.modules.pop(module_name, None)
    if parent_mod is not None and hasattr(parent_mod, attr_name):
        delattr(parent_mod, attr_name)
    for name, mod in stubs.items():
        sys.modules[name] = mod

    try:
        yield importlib.import_module(module_name)
    finally:
        for name, orig in saved_modules.items():
            if orig is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = orig
        parent_after = sys.modules.get(parent_name)
        if parent_after is not None:
            if had_parent_attr:
                setattr(parent_after, attr_name, saved_parent_attr)
            elif hasattr(parent_after, attr_name):
                delattr(parent_after, attr_name)


def _pynput_stubs():
    """Minimal pynput stand-in so Linux/macOS listener modules import on Windows CI."""
    pynput = types.ModuleType("pynput")
    keyboard = types.ModuleType("pynput.keyboard")
    keyboard.Listener = Mock
    keyboard.Key = types.SimpleNamespace()
    keyboard.KeyCode = types.SimpleNamespace()
    pynput.keyboard = keyboard
    return {
        "pynput": pynput,
        "pynput.keyboard": keyboard,
    }


def _windows_stubs(*, class_name: str, hwnd: int = 777):
    win32con = types.ModuleType("win32con")
    win32con.SWP_NOMOVE = 0x0002
    win32con.SWP_NOSIZE = 0x0001
    win32con.SWP_NOACTIVATE = 0x0010
    win32con.WS_EX_TOPMOST = 0x0008
    win32con.GWL_EXSTYLE = -20
    win32con.WS_EX_TOOLWINDOW = 0x00000080
    win32con.WS_EX_APPWINDOW = 0x00040000

    win32gui = types.ModuleType("win32gui")
    win32gui.GetForegroundWindow = lambda: hwnd
    win32gui.GetWindowText = lambda _h: ""
    win32gui.GetWindowLong = lambda _h, idx: win32con.WS_EX_TOPMOST
    win32gui.GetClassName = lambda _h: class_name
    win32gui.IsWindow = lambda _h: True
    win32gui.IsWindowVisible = lambda _h: True
    win32gui.SetWindowPos = lambda *args, **kwargs: None
    win32gui.EnumWindows = lambda callback, extra: callback(hwnd, extra)

    win32process = types.ModuleType("win32process")
    win32process.GetWindowThreadProcessId = lambda _h: (1, os.getpid() + 1000)
    return {
        "win32con": win32con,
        "win32gui": win32gui,
        "win32process": win32process,
    }


class TestSecondaryTaskbarExcluded(unittest.TestCase):
    def test_secondary_tray_is_not_a_pin_target(self):
        stubs = _windows_stubs(class_name="Shell_SecondaryTrayWnd")
        with _load_module_with_stubs("platforms.windows.window_manager", stubs) as mod:
            wm = mod.WindowsWindowManager()
            with self.assertLogs("platforms.windows.window_manager", level="WARNING"):
                self.assertEqual(wm.get_foreground_window(), (0, ""))
            self.assertEqual(wm.get_topmost_windows(), [])

    def test_primary_tray_still_excluded(self):
        stubs = _windows_stubs(class_name="Shell_TrayWnd")
        with _load_module_with_stubs("platforms.windows.window_manager", stubs) as mod:
            wm = mod.WindowsWindowManager()
            with self.assertLogs("platforms.windows.window_manager", level="WARNING"):
                self.assertEqual(wm.get_foreground_window(), (0, ""))


class TestQuitDoesNotRepinAfterCleanup(unittest.TestCase):
    def setUp(self):
        import main

        self.main = main
        self.original_wm = main._window_manager
        self.original_listener = main._hotkey_listener
        self.original_quit_done = main._quit_done
        main._quit_done = False
        reset_state()
        i18n.init("zh_CN")

    def tearDown(self):
        self.main._window_manager = self.original_wm
        self.main._hotkey_listener = self.original_listener
        self.main._quit_done = self.original_quit_done
        reset_state()

    def test_inflight_hotkey_cannot_repin_after_quit_cleanup(self):
        pinned = {"hwnd": None}

        class WM:
            def get_foreground_window(self):
                return 42, "Demo"

            def toggle_topmost(self, hwnd):
                time.sleep(0.2)
                pinned["hwnd"] = hwnd
                return True

            def get_window_pid(self, hwnd):
                return 9

            def is_window_valid(self, hwnd, pid=0):
                return True

            def set_topmost(self, hwnd, on):
                if not on and pinned["hwnd"] == hwnd:
                    pinned["hwnd"] = None
                if on:
                    pinned["hwnd"] = hwnd
                return True

            def query_topmost(self, hwnd):
                return pinned["hwnd"] == hwnd

            def close(self):
                pass

        self.main._window_manager = WM()
        self.main._hotkey_listener = Mock()

        worker = threading.Thread(target=self.main.on_hotkey_triggered)
        worker.start()
        time.sleep(0.05)
        self.main.on_quit()
        worker.join(timeout=2.0)

        self.assertFalse(worker.is_alive())
        self.assertIsNone(pinned["hwnd"])
        self.assertEqual(get_state().managed, {})

    def test_hotkey_after_quit_is_ignored(self):
        wm = Mock()
        wm.get_foreground_window.return_value = (42, "Demo")
        wm.toggle_topmost.return_value = True
        self.main._window_manager = wm
        self.main._hotkey_listener = Mock()
        self.main.on_quit()
        self.main.on_hotkey_triggered()
        wm.toggle_topmost.assert_not_called()


class TestI18nFallback(unittest.TestCase):
    def setUp(self):
        self.original_dir = i18n._get_locales_dir
        self.temp_dir = tempfile.mkdtemp()
        zh_src = Path(self.original_dir()) / "zh_CN.json"
        Path(self.temp_dir, "zh_CN.json").write_text(
            zh_src.read_text(encoding="utf-8"), encoding="utf-8"
        )
        i18n._fallback_translations = {}
        i18n.init("zh_CN")

    def tearDown(self):
        i18n._get_locales_dir = self.original_dir
        i18n._fallback_translations = {}
        i18n.init("zh_CN")
        for name in os.listdir(self.temp_dir):
            os.remove(os.path.join(self.temp_dir, name))
        os.rmdir(self.temp_dir)

    def test_missing_language_file_falls_back_to_default_strings(self):
        i18n._get_locales_dir = lambda: self.temp_dir
        i18n.init("en")
        self.assertEqual(i18n.get_language(), "zh_CN")
        self.assertNotEqual(i18n.t("tray.title"), "tray.title")
        self.assertEqual(i18n.t("tray.title"), "TopMost Tool")

    def test_set_language_missing_file_keeps_usable_ui(self):
        i18n.init("zh_CN")
        i18n._get_locales_dir = lambda: self.temp_dir
        self.assertTrue(i18n.set_language("en"))
        self.assertNotEqual(i18n.t("tray.exit"), "tray.exit")

    def test_missing_key_falls_back_to_default_catalog(self):
        i18n.init("en")
        i18n._translations = {"tray": {"title": "TopMost Tool"}}
        i18n._fallback_translations = {"tray": {"exit": "退出"}}
        self.assertEqual(i18n.t("tray.exit"), "退出")


class TestLinuxMacosStartValidatesHotkey(unittest.TestCase):
    def test_linux_start_rejects_invalid_hotkey(self):
        with _load_module_with_stubs(
            "platforms.linux.hotkey_listener", _pynput_stubs()
        ) as mod:
            listener = mod.LinuxHotkeyListener()
            with self.assertRaises(ValueError):
                listener.start("alt+f4", Mock())
            self.assertIsNone(listener.hotkey)
            self.assertIsNone(listener._listener)

    def test_macos_start_rejects_invalid_hotkey(self):
        with _load_module_with_stubs(
            "platforms.macos.hotkey_listener", _pynput_stubs()
        ) as mod:
            listener = mod.MacOSHotkeyListener()
            with self.assertRaises(ValueError):
                listener.start("not-a-hotkey", Mock())
            self.assertIsNone(listener.hotkey)
            self.assertIsNone(listener._listener)


class TestAutostartPathRefresh(unittest.TestCase):
    def test_refresh_rewrites_run_value_when_enabled(self):
        written = {}

        class FakeWinreg:
            HKEY_CURRENT_USER = object()
            KEY_ALL_ACCESS = 1
            KEY_READ = 2
            REG_SZ = 1

            def OpenKey(self, *args, **kwargs):
                return "key"

            def QueryValueEx(self, key, name):
                return (r'"C:\old\TopMostTool.exe"', self.REG_SZ)

            def SetValueEx(self, key, name, reserved, typ, value):
                written["value"] = value

            def DeleteValue(self, key, name):
                raise AssertionError("should not disable autostart")

            def CloseKey(self, key):
                pass

        fake = FakeWinreg()
        with patch.object(config_manager.sys, "platform", "win32"), \
             patch.object(config_manager, "winreg", fake, create=True), \
             patch.object(config_manager, "update", return_value=True), \
             patch.object(config_manager.sys, "frozen", True, create=True), \
             patch.object(config_manager.sys, "executable", r"D:\new\TopMostTool.exe"):
            config_manager.refresh_autostart_if_enabled()

        self.assertEqual(written.get("value"), r'"D:\new\TopMostTool.exe"')

    def test_refresh_skips_rewrite_when_run_value_already_current(self):
        written = {}

        class FakeWinreg:
            HKEY_CURRENT_USER = object()
            KEY_ALL_ACCESS = 1
            KEY_READ = 2
            REG_SZ = 1

            def OpenKey(self, *args, **kwargs):
                return "key"

            def QueryValueEx(self, key, name):
                return (r'"D:\new\TopMostTool.exe"', self.REG_SZ)

            def SetValueEx(self, key, name, reserved, typ, value):
                written["value"] = value

            def DeleteValue(self, key, name):
                raise AssertionError("should not disable autostart")

            def CloseKey(self, key):
                pass

        fake = FakeWinreg()
        with patch.object(config_manager.sys, "platform", "win32"), \
             patch.object(config_manager, "winreg", fake, create=True), \
             patch.object(config_manager, "update", return_value=True) as updater, \
             patch.object(config_manager, "set_autostart") as setter, \
             patch.object(config_manager.sys, "frozen", True, create=True), \
             patch.object(config_manager.sys, "executable", r"D:\new\TopMostTool.exe"):
            config_manager.refresh_autostart_if_enabled()

        setter.assert_not_called()
        updater.assert_not_called()
        self.assertEqual(written, {})

    def test_refresh_is_noop_off_windows(self):
        with patch.object(config_manager.sys, "platform", "linux"), \
             patch.object(config_manager, "set_autostart") as setter:
            config_manager.refresh_autostart_if_enabled()
        setter.assert_not_called()


class TestCiLinuxAptTimeouts(unittest.TestCase):
    def test_windows_linux_matrix_has_job_timeout_and_bounded_apt(self):
        ci = (Path(__file__).parent.parent / ".github/workflows/ci.yml").read_text(
            encoding="utf-8"
        )
        test_job = ci.split("test-macos:", 1)[0]
        self.assertIn("timeout-minutes: 15", test_job)
        self.assertIn("timeout-minutes: 5", test_job)
        self.assertIn("Acquire::Retries=3", test_job)
        self.assertIn("timeout 90 apt-get", test_job)
        self.assertIn("max_attempts=3", test_job)
        macos_job = ci.split("test-macos:", 1)[1].split("build-windows:", 1)[0]
        self.assertIn("timeout-minutes: 25", macos_job)
        self.assertIn("runs-on: ${{ inputs.macos_runner || 'macos-15' }}", macos_job)
        self.assertNotIn("Acquire::Retries=3", macos_job)


if __name__ == "__main__":
    unittest.main()
