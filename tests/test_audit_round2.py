"""第二轮审计回归测试。"""

import contextlib
import ctypes
import importlib
import os
import sys
import tempfile
import threading
import types
import unittest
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
    }, BadWindow


def _windows_stubs(**overrides):
    win32con = types.ModuleType("win32con")
    win32con.SWP_NOMOVE = 0x0002
    win32con.SWP_NOSIZE = 0x0001
    win32con.SWP_NOACTIVATE = 0x0010
    win32con.WS_EX_TOPMOST = 0x0008
    win32con.GWL_EXSTYLE = -20
    win32con.WS_EX_TOOLWINDOW = 0x00000080
    win32con.WS_EX_APPWINDOW = 0x00040000

    win32gui = types.ModuleType("win32gui")
    win32gui.GetWindowText = overrides.get("GetWindowText", lambda hwnd: "Demo")
    win32gui.IsWindow = overrides.get("IsWindow", lambda hwnd: True)
    win32gui.SetWindowPos = overrides.get("SetWindowPos", lambda *args, **kwargs: None)
    win32gui.GetWindowLong = overrides.get(
        "GetWindowLong", lambda hwnd, idx: win32con.WS_EX_TOPMOST
    )
    win32gui.GetClassName = overrides.get("GetClassName", lambda hwnd: "DemoWnd")
    win32gui.GetForegroundWindow = overrides.get("GetForegroundWindow", lambda: 101)

    win32process = types.ModuleType("win32process")
    win32process.GetWindowThreadProcessId = overrides.get(
        "GetWindowThreadProcessId", lambda hwnd: (1, os.getpid() + 1000)
    )
    return {
        "win32con": win32con,
        "win32gui": win32gui,
        "win32process": win32process,
    }


class TestToggleUsesQueryTopmost(unittest.TestCase):
    def test_toggle_returns_none_when_query_fails(self):
        from platforms.base import WindowManager

        class FakeWM(WindowManager):
            def get_foreground_window(self):
                return 1, "x"

            def is_topmost(self, hwnd):
                return False

            def query_topmost(self, hwnd):
                return None

            def set_topmost(self, hwnd, on):
                raise AssertionError("query failure must not toggle")

            def get_topmost_windows(self):
                return []

        self.assertIsNone(FakeWM().toggle_topmost(1))

    def test_toggle_unpins_when_query_reports_topmost(self):
        from platforms.base import WindowManager

        class FakeWM(WindowManager):
            def __init__(self):
                self.calls = []

            def get_foreground_window(self):
                return 1, "x"

            def is_topmost(self, hwnd):
                return False

            def query_topmost(self, hwnd):
                return True

            def set_topmost(self, hwnd, on):
                self.calls.append((hwnd, on))
                return True

            def get_topmost_windows(self):
                return []

        wm = FakeWM()
        self.assertIs(wm.toggle_topmost(7), False)
        self.assertEqual(wm.calls, [(7, False)])


class TestPruneKeepsUnknownValidity(unittest.TestCase):
    def setUp(self):
        reset_state()

    def tearDown(self):
        reset_state()

    def test_prune_keeps_hwnd_when_validator_raises(self):
        state = get_state()
        state.add_hwnd(101, pid=11)
        removed = state.prune(Mock(side_effect=RuntimeError("probe failed")))
        self.assertEqual(removed, [])
        self.assertTrue(state.is_managed(101))

    def test_prune_keeps_hwnd_when_validator_returns_none(self):
        state = get_state()
        state.add_hwnd(102, pid=12)
        removed = state.prune(lambda hwnd, pid: None)
        self.assertEqual(removed, [])
        self.assertTrue(state.is_managed(102))

    def test_prune_still_removes_confirmed_invalid_hwnd(self):
        state = get_state()
        state.add_hwnd(103, pid=13)
        removed = state.prune(lambda hwnd, pid: False)
        self.assertEqual(removed, [103])
        self.assertFalse(state.is_managed(103))


class TestWindowValidityQueryErrors(unittest.TestCase):
    def test_windows_is_window_valid_raises_on_iswindow_error(self):
        stubs = _windows_stubs(IsWindow=Mock(side_effect=RuntimeError("IsWindow failed")))
        with _load_module_with_stubs("platforms.windows.window_manager", stubs) as mod:
            wm = mod.WindowsWindowManager.__new__(mod.WindowsWindowManager)
            with self.assertRaises(RuntimeError):
                wm.is_window_valid(55, pid=9)

    def test_windows_is_window_valid_keeps_when_pid_unreadable(self):
        stubs = _windows_stubs(
            GetWindowThreadProcessId=Mock(side_effect=RuntimeError("pid failed"))
        )
        with _load_module_with_stubs("platforms.windows.window_manager", stubs) as mod:
            wm = mod.WindowsWindowManager.__new__(mod.WindowsWindowManager)
            with self.assertRaises(RuntimeError):
                wm.is_window_valid(55, pid=9)

    def test_windows_is_window_valid_detects_pid_reuse(self):
        stubs = _windows_stubs(GetWindowThreadProcessId=lambda hwnd: (1, 99))
        with _load_module_with_stubs("platforms.windows.window_manager", stubs) as mod:
            wm = mod.WindowsWindowManager.__new__(mod.WindowsWindowManager)
            self.assertFalse(wm.is_window_valid(55, pid=9))
            self.assertTrue(wm.is_window_valid(55, pid=99))

    def test_linux_is_window_valid_raises_on_transient_error(self):
        stubs, _bad = _linux_stubs()
        with _load_module_with_stubs("platforms.linux.window_manager", stubs) as mod:
            wm = mod.LinuxWindowManager.__new__(mod.LinuxWindowManager)
            wm._lock = threading.RLock()
            display = Mock()
            window = Mock()
            window.get_attributes.side_effect = RuntimeError("x11 boom")
            display.create_resource_object.return_value = window
            wm._display = display
            wm._ewmh = Mock()
            with self.assertRaises(RuntimeError):
                wm.is_window_valid(101, pid=7)

    def test_linux_is_window_valid_false_on_bad_window(self):
        stubs, BadWindow = _linux_stubs()
        with _load_module_with_stubs("platforms.linux.window_manager", stubs) as mod:
            wm = mod.LinuxWindowManager.__new__(mod.LinuxWindowManager)
            wm._lock = threading.RLock()
            display = Mock()
            window = Mock()
            window.get_attributes.side_effect = BadWindow()
            display.create_resource_object.return_value = window
            wm._display = display
            wm._ewmh = Mock()
            self.assertFalse(wm.is_window_valid(101, pid=7))

    def test_macos_query_topmost_none_when_window_list_empty(self):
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
        quartz.CGWindowListCopyWindowInfo = Mock(return_value=[])
        stubs = {"AppKit": appkit, "Quartz": quartz}
        with _load_module_with_stubs("platforms.macos.window_manager", stubs) as mod:
            wm = mod.MacOSWindowManager()
            self.assertIsNone(wm.query_topmost(1001))


class TestSetTopmostReadbackUnknown(unittest.TestCase):
    def test_windows_set_topmost_succeeds_when_readback_fails(self):
        reads = {"n": 0}

        def flaky_style(hwnd, idx):
            reads["n"] += 1
            raise RuntimeError("style failed")

        stubs = _windows_stubs(GetWindowLong=flaky_style)
        with _load_module_with_stubs("platforms.windows.window_manager", stubs) as mod:
            wm = mod.WindowsWindowManager.__new__(mod.WindowsWindowManager)
            wm._is_admin = True
            self.assertTrue(wm.set_topmost(55, True))
            self.assertGreaterEqual(reads["n"], 1)

    def test_linux_set_topmost_succeeds_when_readback_fails_after_set(self):
        stubs, _bad = _linux_stubs()
        with _load_module_with_stubs("platforms.linux.window_manager", stubs) as mod:
            wm = mod.LinuxWindowManager.__new__(mod.LinuxWindowManager)
            wm._lock = threading.RLock()
            display = Mock()
            window = Mock()
            window.get_wm_name.return_value = "Demo"
            display.create_resource_object.return_value = window
            wm._display = display
            ewmh = Mock()
            ewmh.getWmName.return_value = "Demo"
            ewmh.display = Mock()
            calls = {"n": 0}

            def get_state(window, str=False):
                calls["n"] += 1
                if calls["n"] == 1:
                    return []
                raise RuntimeError("readback boom")

            ewmh.getWmState.side_effect = get_state
            wm._ewmh = ewmh
            self.assertTrue(wm.set_topmost(101, True))
            ewmh.setWmState.assert_called()


class TestLinuxForegroundFilter(unittest.TestCase):
    def _make_wm(self, *, window_types=None, pid=None, type_error=None):
        stubs, _bad = _linux_stubs()
        loaded = _load_module_with_stubs("platforms.linux.window_manager", stubs)
        mod = loaded.__enter__()
        self.addCleanup(lambda: loaded.__exit__(None, None, None))

        wm = mod.LinuxWindowManager.__new__(mod.LinuxWindowManager)
        wm._lock = threading.RLock()
        window = Mock()
        window.id = 4242
        window.get_wm_name.return_value = "Demo"
        ewmh = Mock()
        ewmh.getActiveWindow.return_value = window
        ewmh.getWmName.return_value = "Demo"
        if type_error is not None:
            ewmh.getWmWindowType.side_effect = type_error
        else:
            ewmh.getWmWindowType.return_value = window_types or ["_NET_WM_WINDOW_TYPE_NORMAL"]
        ewmh.getWmPid.return_value = os.getpid() + 50 if pid is None else pid
        wm._display = Mock()
        wm._ewmh = ewmh
        return wm

    def test_excludes_desktop_dock_and_self(self):
        cases = [
            ({"window_types": ["_NET_WM_WINDOW_TYPE_DESKTOP"]}, "DESKTOP"),
            ({"window_types": ["_NET_WM_WINDOW_TYPE_DOCK"]}, "DOCK"),
            ({"pid": os.getpid()}, "本进程窗口"),
        ]
        for kwargs, reason in cases:
            with self.subTest(reason=reason):
                wm = self._make_wm(**kwargs)
                with self.assertLogs("platforms.linux.window_manager", level="WARNING") as cm:
                    self.assertEqual(wm.get_foreground_window(), (0, ""))
                self.assertTrue(any(reason in msg for msg in cm.output))

    def test_allows_normal_window_and_type_query_failure(self):
        wm = self._make_wm(window_types=["_NET_WM_WINDOW_TYPE_NORMAL"], pid=os.getpid() + 9)
        self.assertEqual(wm.get_foreground_window(), (4242, "Demo"))

        wm = self._make_wm(type_error=RuntimeError("type failed"), pid=os.getpid() + 9)
        with self.assertLogs("platforms.linux.window_manager", level="WARNING"):
            self.assertEqual(wm.get_foreground_window(), (4242, "Demo"))


class TestSingleInstanceHardening(unittest.TestCase):
    def test_windows_mutex_uses_saved_last_error(self):
        from core import single_instance

        kernel32 = Mock()
        kernel32.CreateMutexW.return_value = 0x100000001
        fake_ctypes = Mock()
        fake_ctypes.WinDLL.return_value = kernel32
        fake_ctypes.get_last_error.return_value = 183
        fake_ctypes.c_void_p = ctypes.c_void_p
        fake_ctypes.c_bool = ctypes.c_bool
        fake_ctypes.c_wchar_p = ctypes.c_wchar_p
        fake_ctypes.set_last_error = Mock()

        with patch.object(single_instance.sys, "platform", "win32"), \
             patch.dict(sys.modules, {"ctypes": fake_ctypes}):
            self.assertFalse(single_instance.acquire())
        fake_ctypes.WinDLL.assert_called_with("kernel32", use_last_error=True)
        kernel32.CloseHandle.assert_called()

    @unittest.skipIf(sys.platform == "win32", "POSIX lock path")
    def test_posix_lock_is_per_user(self):
        from core import single_instance

        single_instance.release()
        self.assertTrue(single_instance.acquire())
        try:
            lock_path = single_instance._LOCK_FILE
            self.assertTrue(lock_path.endswith("topmost-tool.lock") or "topmost-tool-" in lock_path)
            self.assertNotEqual(lock_path, os.path.join(tempfile.gettempdir(), "topmost-tool.lock"))
            self.assertTrue(os.path.exists(lock_path))
        finally:
            single_instance.release()


class TestSilentFailureFeedback(unittest.TestCase):
    def setUp(self):
        import main

        self.main = main
        self.original_wm = main._window_manager
        reset_state()
        i18n.init("zh_CN")

    def tearDown(self):
        self.main._window_manager = self.original_wm
        reset_state()
        i18n.init("zh_CN")

    def test_on_unpin_window_unexpected_error_notifies(self):
        wm = Mock()
        wm.is_window_valid.return_value = True
        wm.set_topmost.side_effect = RuntimeError("unpin boom")
        self.main._window_manager = wm
        tray = Mock()
        state = get_state()
        state.set_tray(tray)
        state.add_hwnd(1001, pid=42)

        with self.assertLogs(self.main.log, level="ERROR"):
            self.main.on_unpin_window(1001)

        self.assertTrue(state.is_managed(1001))
        tray.notify.assert_called_once_with(
            i18n.t("notifications.unpin_failed"), "", force=True
        )

    def test_hotkey_start_failure_uses_startup_failure(self):
        with patch.object(self.main, "_startup_failure", side_effect=SystemExit(1)) as startup, \
             patch("core.single_instance.acquire", return_value=True), \
             patch("platforms.get_platform", return_value="linux"), \
             patch("platforms.get_window_manager", return_value=Mock()), \
             patch("platforms.get_hotkey_listener") as listener_factory, \
             patch.object(config_manager, "load", return_value=config_manager.AppConfig()):
            listener = Mock()
            listener.start.side_effect = RuntimeError("hook failed")
            listener_factory.return_value = listener
            with self.assertRaises(SystemExit):
                self.main.main()
        startup.assert_called_once()
        self.assertIsInstance(startup.call_args.args[0], RuntimeError)


if __name__ == "__main__":
    unittest.main()
