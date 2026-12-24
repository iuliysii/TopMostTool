"""第三轮审计回归测试。"""

import contextlib
import importlib
import os
import sys
import threading
import time
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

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


def _macos_stubs(window_list):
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
    quartz.CGWindowListCopyWindowInfo = Mock(return_value=window_list)
    return {"AppKit": appkit, "Quartz": quartz}


class TestWindowsHotkeyUpdateRollback(unittest.TestCase):
    def _make_keyboard_stub(self):
        kb = types.ModuleType("keyboard")
        kb.add_hotkey = Mock(side_effect=lambda *args, **kwargs: object())
        kb.remove_hotkey = Mock()
        return kb

    def test_update_hotkey_rolls_back_when_old_hook_remove_fails(self):
        kb_stub = self._make_keyboard_stub()
        with _load_module_with_stubs(
            "platforms.windows.hotkey_listener", {"keyboard": kb_stub}
        ) as mod:
            listener = mod.WindowsHotkeyListener()
            listener.start("ctrl+space", Mock())
            old_hook = listener._hook

            def fail_old(hook):
                if hook is old_hook:
                    raise RuntimeError("unhook failed")

            kb_stub.remove_hotkey.side_effect = fail_old
            with self.assertRaises(RuntimeError):
                listener.update_hotkey("ctrl+f9")

            self.assertEqual(listener.hotkey, "ctrl+space")
            self.assertIs(listener._hook, old_hook)
            removed = [call.args[0] for call in kb_stub.remove_hotkey.call_args_list]
            self.assertIn(old_hook, removed)
            self.assertEqual(kb_stub.add_hotkey.call_count, 2)
            self.assertTrue(
                any(hook is not old_hook for hook in removed),
                "failed update must also unregister the newly added hook",
            )

    def test_start_and_update_reject_invalid_hotkey(self):
        kb_stub = self._make_keyboard_stub()
        with _load_module_with_stubs(
            "platforms.windows.hotkey_listener", {"keyboard": kb_stub}
        ) as mod:
            listener = mod.WindowsHotkeyListener()
            with self.assertRaises(ValueError):
                listener.start("not-a-hotkey", Mock())
            kb_stub.add_hotkey.assert_not_called()

            listener.start("ctrl+space", Mock())
            with self.assertRaises(ValueError):
                listener.update_hotkey("alt+f4")
            self.assertEqual(listener.hotkey, "ctrl+space")
            listener.stop()


class TestMacosWindowValidityEmptyList(unittest.TestCase):
    def test_is_window_valid_raises_when_window_list_empty(self):
        stubs = _macos_stubs([])
        with _load_module_with_stubs("platforms.macos.window_manager", stubs) as mod:
            wm = mod.MacOSWindowManager()
            with self.assertRaises(RuntimeError):
                wm.is_window_valid(1001)

    def test_is_window_valid_false_when_pid_missing_from_nonempty_list(self):
        stubs = _macos_stubs([{"kCGWindowOwnerPID": 2002, "kCGWindowLayer": 0}])
        with _load_module_with_stubs("platforms.macos.window_manager", stubs) as mod:
            wm = mod.MacOSWindowManager()
            self.assertFalse(wm.is_window_valid(1001))
            self.assertTrue(wm.is_window_valid(2002))


class TestLinuxPollDoesNotHoldLock(unittest.TestCase):
    def test_query_topmost_proceeds_while_set_topmost_polls(self):
        stubs = _linux_stubs()
        with _load_module_with_stubs("platforms.linux.window_manager", stubs) as mod:
            wm = mod.LinuxWindowManager.__new__(mod.LinuxWindowManager)
            wm._lock = threading.RLock()
            display = Mock()
            window = Mock()
            window.get_wm_name.return_value = "Slow Window"
            display.create_resource_object.return_value = window
            wm._display = display

            ewmh = Mock()
            ewmh.getWmName.return_value = "Slow Window"
            ewmh.display = Mock()
            ewmh.getWmState.return_value = []
            wm._ewmh = ewmh

            started = threading.Event()
            finished = threading.Event()

            def do_pin():
                started.set()
                wm.set_topmost(101, True)
                finished.set()

            worker = threading.Thread(target=do_pin)
            worker.start()
            self.assertTrue(started.wait(1.0))
            time.sleep(0.05)
            query_started = time.monotonic()
            self.assertIs(wm.query_topmost(101), False)
            query_elapsed = time.monotonic() - query_started
            worker.join(2.0)
            self.assertTrue(finished.is_set())
            self.assertLess(
                query_elapsed,
                0.2,
                "query_topmost blocked while set_topmost held the X11 lock during polling",
            )


class TestStartupFailureCleansRuntime(unittest.TestCase):
    def setUp(self):
        import main

        self.main = main
        self.original_wm = main._window_manager
        self.original_listener = main._hotkey_listener
        reset_state()
        i18n.init("zh_CN")

    def tearDown(self):
        self.main._window_manager = self.original_wm
        self.main._hotkey_listener = self.original_listener
        reset_state()

    def test_startup_failure_stops_listener_and_closes_window_manager(self):
        listener = Mock()
        wm = Mock()
        self.main._hotkey_listener = listener
        self.main._window_manager = wm

        with patch.object(self.main, "_display_available", return_value=False), \
             patch.object(self.main.sys, "exit", side_effect=SystemExit(1)), \
             patch("builtins.print"):
            with self.assertRaises(SystemExit):
                self.main._startup_failure(RuntimeError("hook failed"))

        listener.stop.assert_called_once()
        wm.close.assert_called_once()
        self.assertIsNone(self.main._hotkey_listener)


class TestUnpinRefreshesUnknownPid(unittest.TestCase):
    def setUp(self):
        import main

        self.main = main
        self.original_wm = main._window_manager
        reset_state()
        i18n.init("zh_CN")

    def tearDown(self):
        self.main._window_manager = self.original_wm
        reset_state()

    def test_on_unpin_window_refreshes_pid_zero_before_validity_check(self):
        wm = Mock()
        wm.get_window_pid.return_value = 77
        wm.is_window_valid.return_value = True
        wm.set_topmost.return_value = True
        self.main._window_manager = wm

        state = get_state()
        state.add_hwnd(1001, pid=0)
        tray = Mock()
        state.set_tray(tray)

        self.main.on_unpin_window(1001)

        wm.get_window_pid.assert_called_once_with(1001)
        wm.is_window_valid.assert_called_once_with(1001, 77)
        wm.set_topmost.assert_called_once_with(1001, False)
        self.assertFalse(state.is_managed(1001))


class TestCiMacosQueueTimeoutPolicy(unittest.TestCase):
    def test_pr_does_not_queue_hosted_macos_but_main_keeps_macos_15(self):
        ci = (Path(__file__).parent.parent / ".github/workflows/ci.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn("macos-15", ci)
        self.assertIn("macos_runner", ci)
        self.assertIn("timeout-minutes: 25", ci)
        self.assertIn("github.event_name != 'pull_request'", ci)
        self.assertNotIn("continue-on-error: true", ci)
        macos_job = ci.split("test-macos:", 1)[1].split("build-windows:", 1)[0]
        self.assertIn("pytest tests/", macos_job)
        self.assertIn("runs-on: ${{ inputs.macos_runner || 'macos-15' }}", macos_job)


if __name__ == "__main__":
    unittest.main()
