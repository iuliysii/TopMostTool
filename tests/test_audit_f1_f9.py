"""审计项 F1–F9 回归测试。"""

import contextlib
import importlib
import json
import logging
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


def _linux_stubs():
    xlib = types.ModuleType("Xlib")
    xlib.X = types.SimpleNamespace()
    xlib.display = types.SimpleNamespace(Display=Mock)
    xlib_error = types.ModuleType("Xlib.error")

    class BadWindow(Exception):
        pass

    xlib_error.BadWindow = BadWindow
    xlib.error = xlib_error
    protocol = types.ModuleType("Xlib.protocol")
    event = types.ModuleType("Xlib.protocol.event")
    protocol.event = event
    ewmh_mod = types.ModuleType("ewmh")
    ewmh_mod.EWMH = Mock
    return {
        "Xlib": xlib,
        "Xlib.error": xlib_error,
        "Xlib.protocol": protocol,
        "Xlib.protocol.event": event,
        "ewmh": ewmh_mod,
    }


class DelayedEWMH:
    """第一次立即回读仍返回旧状态，随后才应用 _NET_WM_STATE。"""

    def __init__(self, initially_above=False):
        self.above = initially_above
        self.pending = None
        self.stale_reads_remaining = 0
        self.display = Mock()
        self.get_wm_state_calls = 0

    def getWmName(self, window):
        return "Delayed Window"

    def getWmState(self, window, str=False):
        self.get_wm_state_calls += 1
        if self.pending is not None:
            if self.stale_reads_remaining > 0:
                self.stale_reads_remaining -= 1
            else:
                self.above = self.pending
                self.pending = None
        return ["_NET_WM_STATE_ABOVE"] if self.above else []

    def setWmState(self, window, action, state):
        self.pending = bool(action)
        self.stale_reads_remaining = 1


class TestLinuxAsyncWmStateReadback(unittest.TestCase):
    """F1: pin/unpin 在 WM 异步应用状态时仍应成功。"""

    def _make_wm(self, ewmh):
        stubs = _linux_stubs()
        with _load_module_with_stubs("platforms.linux.window_manager", stubs) as mod:
            wm = mod.LinuxWindowManager.__new__(mod.LinuxWindowManager)
            wm._lock = threading.RLock()
            display = Mock()
            window = Mock()
            window.get_wm_name.return_value = "Delayed Window"
            display.create_resource_object.return_value = window
            wm._display = display
            wm._ewmh = ewmh
            return wm, mod

    def test_pin_and_unpin_succeed_when_first_read_is_stale(self):
        ewmh = DelayedEWMH(initially_above=False)
        wm, _mod = self._make_wm(ewmh)

        started = time.monotonic()
        self.assertTrue(wm.set_topmost(101, True))
        self.assertTrue(ewmh.above)
        self.assertGreaterEqual(ewmh.get_wm_state_calls, 2)

        self.assertTrue(wm.set_topmost(101, False))
        self.assertFalse(ewmh.above)
        self.assertLess(time.monotonic() - started, 2.0)

    def test_query_topmost_returns_none_on_error(self):
        ewmh = DelayedEWMH()
        ewmh.getWmState = Mock(side_effect=RuntimeError("ewmh boom"))
        wm, _mod = self._make_wm(ewmh)
        self.assertIsNone(wm.query_topmost(101))
        self.assertFalse(wm.is_topmost(101))


class TestQueryTopmostDistinguishesErrors(unittest.TestCase):
    """F4: 查询异常返回 None，is_topmost 仍折叠为 False。"""

    def test_windows_query_error_returns_none(self):
        win32con = types.ModuleType("win32con")
        win32con.SWP_NOMOVE = 0x0002
        win32con.SWP_NOSIZE = 0x0001
        win32con.SWP_NOACTIVATE = 0x0010
        win32con.WS_EX_TOPMOST = 0x0008
        win32con.GWL_EXSTYLE = -20
        win32gui = types.ModuleType("win32gui")
        win32gui.GetWindowLong = Mock(side_effect=RuntimeError("style failed"))
        win32process = types.ModuleType("win32process")
        stubs = {
            "win32con": win32con,
            "win32gui": win32gui,
            "win32process": win32process,
        }
        with _load_module_with_stubs("platforms.windows.window_manager", stubs) as mod:
            wm = mod.WindowsWindowManager.__new__(mod.WindowsWindowManager)
            wm._is_admin = False
            self.assertIsNone(wm.query_topmost(55))
            self.assertFalse(wm.is_topmost(55))

    def test_macos_query_error_returns_none(self):
        appkit = types.ModuleType("AppKit")
        ns_workspace = Mock()
        ns_workspace.sharedWorkspace.return_value = Mock()
        appkit.NSWorkspace = ns_workspace
        quartz = types.ModuleType("Quartz")
        quartz.kCGNullWindowID = 0
        quartz.kCGFloatingWindowLevelKey = 5
        quartz.kCGWindowListOptionOnScreenOnly = 1
        quartz.kCGWindowListExcludeDesktopElements = 16
        quartz.CGWindowLevelForKey = lambda _key: 3
        quartz.CGWindowListCopyWindowInfo = Mock(side_effect=RuntimeError("quartz boom"))
        stubs = {"AppKit": appkit, "Quartz": quartz}
        with _load_module_with_stubs("platforms.macos.window_manager", stubs) as mod:
            wm = mod.MacOSWindowManager()
            self.assertIsNone(wm.query_topmost(1001))
            self.assertFalse(wm.is_topmost(1001))

    def test_tray_keeps_managed_window_when_query_returns_none(self):
        from ui.tray_app import TrayApp

        temp_dir = tempfile.mkdtemp()
        config_file = os.path.join(temp_dir, "config.json")
        original_path = config_manager._config_path
        config_manager._config_path = lambda: config_file
        config_manager._config_cache = config_manager.AppConfig()
        reset_state()
        i18n.init("zh_CN")
        tray = None
        try:
            fake_icon = Mock()
            fake_icon.HAS_NOTIFICATION = True
            with patch("ui.tray_app.pystray.Icon", return_value=fake_icon):
                tray = TrayApp()
            fake_wm = Mock()
            fake_wm.is_window_valid.return_value = True
            fake_wm.query_topmost.return_value = None
            fake_wm.get_topmost_windows.return_value = []
            tray._window_manager = fake_wm
            state = get_state()
            state.add_hwnd(101, pid=9999)

            labels = [sub.text for sub in list(tray._generate_topmost_submenu())[0].submenu.items]
            self.assertEqual(labels, ["📌 （无标题窗口）"])
            self.assertEqual(state.managed_hwnds, {101})
            fake_wm.query_topmost.assert_called_with(101)
        finally:
            if tray is not None:
                if tray._on_config_changed in config_manager._change_callbacks:
                    config_manager._change_callbacks.remove(tray._on_config_changed)
                if tray._on_language_changed in i18n._change_callbacks:
                    i18n._change_callbacks.remove(tray._on_language_changed)
            reset_state()
            config_manager._config_path = original_path
            config_manager._config_cache = None
            for name in os.listdir(temp_dir):
                os.remove(os.path.join(temp_dir, name))
            os.rmdir(temp_dir)


class TestFrozenPerUserConfig(unittest.TestCase):
    """F3: 打包版配置写到每用户目录，并可从 exe 旁旧文件迁移。"""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.exe_dir = os.path.join(self.temp_dir, "app")
        os.makedirs(self.exe_dir)
        self.exe_path = os.path.join(self.exe_dir, "TopMostTool")
        Path(self.exe_path).write_text("", encoding="utf-8")
        self.user_home = os.path.join(self.temp_dir, "home")
        os.makedirs(self.user_home)
        self.xdg = os.path.join(self.user_home, ".config")
        self.appdata = os.path.join(self.user_home, "AppData", "Roaming")
        os.makedirs(self.xdg)
        os.makedirs(self.appdata)
        self._orig_frozen = getattr(sys, "frozen", False)
        self._had_frozen = hasattr(sys, "frozen")
        self._orig_executable = sys.executable
        self._env = {
            "HOME": os.environ.get("HOME"),
            "USERPROFILE": os.environ.get("USERPROFILE"),
            "XDG_CONFIG_HOME": os.environ.get("XDG_CONFIG_HOME"),
            "APPDATA": os.environ.get("APPDATA"),
        }
        sys.frozen = True
        sys.executable = self.exe_path
        os.environ["HOME"] = self.user_home
        os.environ["USERPROFILE"] = self.user_home
        os.environ["XDG_CONFIG_HOME"] = self.xdg
        os.environ["APPDATA"] = self.appdata
        config_manager._config_cache = None

    def tearDown(self):
        if self._had_frozen:
            sys.frozen = self._orig_frozen
        elif hasattr(sys, "frozen"):
            delattr(sys, "frozen")
        sys.executable = self._orig_executable
        for key, value in self._env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        config_manager._config_cache = None
        for root, dirs, files in os.walk(self.temp_dir, topdown=False):
            for name in files:
                os.chmod(os.path.join(root, name), 0o644)
                os.remove(os.path.join(root, name))
            for name in dirs:
                os.chmod(os.path.join(root, name), 0o755)
                os.rmdir(os.path.join(root, name))
        os.rmdir(self.temp_dir)

    def _expected_config_path(self):
        return os.path.join(config_manager.user_config_dir(), "config.json")

    def test_explicit_path_argument_is_respected(self):
        explicit = os.path.join(self.temp_dir, "custom.json")
        self.assertEqual(config_manager._config_path(explicit), explicit)

    def test_frozen_config_uses_per_user_dir_not_executable_dir(self):
        path = config_manager._config_path()
        self.assertEqual(path, self._expected_config_path())
        self.assertFalse(path.startswith(self.exe_dir))
        cfg = config_manager.AppConfig(hotkey="ctrl+f9")
        self.assertTrue(config_manager.save(cfg))
        self.assertTrue(os.path.exists(path))
        self.assertFalse(os.path.exists(os.path.join(self.exe_dir, "config.json")))

    def test_migrates_legacy_config_from_readonly_executable_dir(self):
        legacy = os.path.join(self.exe_dir, "config.json")
        with open(legacy, "w", encoding="utf-8") as f:
            json.dump({"hotkey": "ctrl+f12", "language": "en"}, f)
        os.chmod(legacy, 0o444)
        os.chmod(self.exe_dir, 0o555)
        try:
            loaded = config_manager.load()
        finally:
            os.chmod(self.exe_dir, 0o755)
        self.assertEqual(loaded.hotkey, "ctrl+f12")
        self.assertEqual(loaded.language, "en")
        self.assertTrue(os.path.exists(self._expected_config_path()))


class TestStartupFailureGuard(unittest.TestCase):
    """F5: 启动异常给出可读提示，无显示时不弹窗。"""

    def test_startup_failure_prints_message_and_skips_dialog_without_display(self):
        import main

        with patch.object(main, "_display_available", return_value=False), \
             patch.object(main.sys, "exit", side_effect=SystemExit(1)) as mock_exit, \
             patch("tkinter.Tk") as mock_tk, \
             patch("builtins.print") as mock_print:
            with self.assertRaises(SystemExit):
                main._startup_failure(RuntimeError("DisplayNameError: DISPLAY missing"))
        mock_exit.assert_called_once_with(1)
        mock_tk.assert_not_called()
        printed = " ".join(str(call.args[0]) for call in mock_print.call_args_list)
        self.assertIn("DisplayNameError", printed)

    def test_startup_failure_shows_dialog_when_display_available(self):
        import main

        fake_root = Mock()
        with patch.object(main, "_display_available", return_value=True), \
             patch.object(main.sys, "exit", side_effect=SystemExit(1)), \
             patch("tkinter.Tk", return_value=fake_root), \
             patch("tkinter.messagebox.showerror") as mock_box:
            with self.assertRaises(SystemExit):
                main._startup_failure(RuntimeError("boom"))
        mock_box.assert_called_once()
        fake_root.destroy.assert_called()


class TestFrozenRotatingLog(unittest.TestCase):
    """F6: 打包版写入滚动日志，重复 setup 不叠加 handler。"""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self._orig_xdg = os.environ.get("XDG_CONFIG_HOME")
        self._orig_appdata = os.environ.get("APPDATA")
        os.environ["XDG_CONFIG_HOME"] = self.temp_dir
        os.environ["APPDATA"] = self.temp_dir
        self._orig_frozen = getattr(sys, "frozen", False)
        self._had_frozen = hasattr(sys, "frozen")
        self._orig_stdout = sys.stdout
        self._saved_handlers = list(logging.getLogger().handlers)
        import core.logger as logger_mod
        self._saved_configured = logger_mod._CONFIGURED

    def tearDown(self):
        sys.stdout = self._orig_stdout
        if self._had_frozen:
            sys.frozen = self._orig_frozen
        elif hasattr(sys, "frozen"):
            delattr(sys, "frozen")
        if self._orig_xdg is None:
            os.environ.pop("XDG_CONFIG_HOME", None)
        else:
            os.environ["XDG_CONFIG_HOME"] = self._orig_xdg
        if self._orig_appdata is None:
            os.environ.pop("APPDATA", None)
        else:
            os.environ["APPDATA"] = self._orig_appdata
        import core.logger as logger_mod
        root = logging.getLogger()
        for handler in list(root.handlers):
            root.removeHandler(handler)
            if handler not in self._saved_handlers:
                try:
                    handler.close()
                except Exception:
                    pass
        for handler in self._saved_handlers:
            root.addHandler(handler)
        logger_mod._CONFIGURED = self._saved_configured
        for root_dir, dirs, files in os.walk(self.temp_dir, topdown=False):
            for name in files:
                os.remove(os.path.join(root_dir, name))
            for name in dirs:
                os.rmdir(os.path.join(root_dir, name))
        os.rmdir(self.temp_dir)

    def test_frozen_setup_adds_rotating_handler_once(self):
        import core.logger as logger_mod
        from logging.handlers import RotatingFileHandler

        logger_mod._CONFIGURED = False
        root = logging.getLogger()
        for handler in list(root.handlers):
            root.removeHandler(handler)

        sys.frozen = True
        sys.stdout = None
        logger_mod.setup_logging()
        logger_mod.setup_logging()

        rotating = [h for h in logging.getLogger().handlers if isinstance(h, RotatingFileHandler)]
        self.assertEqual(len(rotating), 1)
        log_path = Path(config_manager.user_config_dir()) / "logs" / "topmost-tool.log"
        self.assertTrue(log_path.exists() or rotating[0].baseFilename == str(log_path))
        logging.getLogger("f6").info("frozen log line")
        rotating[0].flush()
        self.assertIn("frozen log line", log_path.read_text(encoding="utf-8"))


class TestDialogFailureNotification(unittest.TestCase):
    """F7: 对话框子进程失败时强制通知用户。"""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.config_file = os.path.join(self.temp_dir, "config.json")
        self.original_path = config_manager._config_path
        config_manager._config_path = lambda: self.config_file
        config_manager._config_cache = config_manager.AppConfig()
        i18n.init("zh_CN")
        self.trays = []

    def tearDown(self):
        from tests.test_tray_dialog_and_save import _cleanup_tray

        for tray in self.trays:
            _cleanup_tray(tray)
        config_manager._config_path = self.original_path
        config_manager._config_cache = None
        for name in os.listdir(self.temp_dir):
            os.remove(os.path.join(self.temp_dir, name))
        os.rmdir(self.temp_dir)

    def _tray(self):
        from tests.test_tray_dialog_and_save import _make_tray

        tray, icon = _make_tray()
        self.trays.append(tray)
        return tray, icon

    def test_settings_nonzero_exit_notifies(self):
        tray, icon = self._tray()
        notified = threading.Event()
        calls = []

        def record(title, msg, force=False):
            calls.append((title, msg, force))
            notified.set()

        tray.notify = record
        failed = Mock(returncode=1, stdout="", stderr="boom")
        with patch("ui.tray_app.subprocess.run", return_value=failed):
            tray._show_settings(icon, None)
            self.assertTrue(notified.wait(timeout=3.0))
        self.assertEqual(
            calls,
            [(i18n.t("tray.settings"), i18n.t("notifications.dialog_failed"), True)],
        )

    def test_hotkey_dialog_exception_notifies(self):
        tray, icon = self._tray()
        notified = threading.Event()
        calls = []

        def record(title, msg, force=False):
            calls.append((title, msg, force))
            notified.set()

        tray.notify = record
        with patch("ui.tray_app.subprocess.run", side_effect=OSError("spawn failed")):
            tray._show_hotkey_settings(icon, None)
            self.assertTrue(notified.wait(timeout=3.0))
        self.assertEqual(
            calls,
            [(i18n.t("hotkey_dialog.title"), i18n.t("notifications.dialog_failed"), True)],
        )


class TestDocsAndLocaleKeys(unittest.TestCase):
    """F8 与 locale 键集合一致性。"""

    def test_locale_key_sets_match(self):
        root = Path(__file__).parent.parent / "locales"

        def keys(obj, prefix=""):
            found = set()
            if isinstance(obj, dict):
                for key, value in obj.items():
                    path = f"{prefix}.{key}" if prefix else key
                    found.add(path)
                    found.update(keys(value, path))
            return found

        zh = json.loads((root / "zh_CN.json").read_text(encoding="utf-8"))
        en = json.loads((root / "en.json").read_text(encoding="utf-8"))
        self.assertEqual(keys(zh), keys(en))
        self.assertIn("notifications.dialog_failed", keys(zh))
        self.assertIn("notifications.startup_failed", keys(zh))

    def test_readme_autostart_and_config_path(self):
        root = Path(__file__).parent.parent
        zh = (root / "README.md").read_text(encoding="utf-8")
        en = (root / "README_EN.md").read_text(encoding="utf-8")
        self.assertNotIn("LaunchAgent", zh)
        self.assertNotIn("LaunchAgent", en)
        self.assertNotIn(".desktop", zh)
        self.assertNotIn(".desktop", en)
        self.assertNotIn('"version": "1.1"', zh)
        self.assertNotIn('"version": "1.1"', en)
        self.assertIn("%APPDATA%", zh)
        self.assertIn("topmost-tool", zh)
        self.assertIn("%APPDATA%", en)


class TestCiLinuxTrayBundleAndPermissions(unittest.TestCase):
    """F2/F9: Linux 打包依赖 gi，Build Linux 仍仅在 tag/dispatch 时运行。"""

    def test_linux_build_installs_gi_and_stays_gated(self):
        root = Path(__file__).parent.parent
        ci = (root / ".github/workflows/ci.yml").read_text(encoding="utf-8")
        script = (root / "scripts/build_linux.sh").read_text(encoding="utf-8")
        self.assertIn("python3-gi", ci)
        self.assertIn("gir1.2-gtk-3.0", ci)
        self.assertIn("gir1.2-ayatanaappindicator3-0.1", ci)
        self.assertIn("libayatana-appindicator3-dev", ci)
        self.assertNotIn("libappindicator3-dev", ci)
        self.assertNotIn("libappindicator3-1", ci)
        self.assertIn("--system-site-packages", ci)
        self.assertIn("permissions:\n  contents: read", ci)
        self.assertEqual(ci.count("contents: write"), 1)
        self.assertIn("overwrite: true", ci)
        self.assertIn("actions/setup-python@v6", ci)
        self.assertIn("actions/upload-artifact@v7", ci)
        self.assertIn("actions/download-artifact@v8", ci)
        self.assertNotIn("build-macos:", ci)
        self.assertIn("built_macos", ci)
        self.assertIn("macos_runner", ci)
        linux_job = ci.split("build-linux:", 1)[1].split("release:", 1)[0]
        self.assertIn("startsWith(github.ref, 'refs/tags/v')", linux_job)
        self.assertIn("python3-gi", script)
        self.assertIn("gi.repository", script)

        pypi = (root / ".github/workflows/publish_pypi.yml").read_text(encoding="utf-8")
        self.assertIn("actions/setup-python@v6", pypi)
        self.assertIn("actions/upload-artifact@v7", pypi)


if __name__ == "__main__":
    unittest.main()
