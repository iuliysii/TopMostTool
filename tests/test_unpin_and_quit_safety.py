"""
test_unpin_and_quit_safety.py  —  取消置顶与退出清理路径句柄校验、异常隔离与顺序回归测试
"""

import gc
import os
import sys
import threading
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import config_manager
from core import i18n
from core.app_state import get_state, reset_state


def _make_tray(on_quit=None):
    """构造不依赖系统托盘/显示器的 TrayApp 实例。"""
    from ui.tray_app import TrayApp

    fake_icon = Mock()
    fake_icon.HAS_NOTIFICATION = True
    with patch("ui.tray_app.pystray.Icon", return_value=fake_icon):
        tray = TrayApp(on_quit=on_quit)
    return tray, fake_icon


def _cleanup_tray(tray):
    if tray._on_config_changed in config_manager._change_callbacks:
        config_manager._change_callbacks.remove(tray._on_config_changed)
    if tray._on_language_changed in i18n._change_callbacks:
        i18n._change_callbacks.remove(tray._on_language_changed)


class TestUnpinAndQuitSafety(unittest.TestCase):
    """取消置顶与退出清理路径的句柄校验、异常隔离及执行顺序回归测试。"""

    @classmethod
    def setUpClass(cls):
        gc.collect()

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
        i18n.init("zh_CN")

    def test_on_clear_all_prunes_invalid_handles_without_calling_set_topmost(self):
        wm = Mock()
        wm.is_window_valid.side_effect = lambda hwnd, pid: (hwnd, pid) == (1002, 20)
        wm.set_topmost.return_value = True
        self.main._window_manager = wm

        tray = Mock()
        state = get_state()
        state.set_tray(tray)
        state.add_hwnd(1001, pid=10)
        state.add_hwnd(1002, pid=20)

        with self.assertLogs(self.main.log, level="INFO"):
            self.main.on_clear_all()

        wm.set_topmost.assert_called_once_with(1002, False)
        self.assertEqual(state.get_hwnds(), [])
        self.assertFalse(state.is_managed(1001))
        self.assertFalse(state.is_managed(1002))
        tray.notify.assert_called_once_with(
            i18n.t("notifications.all_unpinned"),
            i18n.t("notifications.windows_restored"),
        )

    def test_on_clear_all_only_invalid_handles_removes_records_without_set_topmost(self):
        wm = Mock()
        wm.is_window_valid.return_value = False
        self.main._window_manager = wm

        tray = Mock()
        state = get_state()
        state.set_tray(tray)
        state.add_hwnd(1001, pid=10)

        with self.assertLogs(self.main.log, level="INFO"):
            self.main.on_clear_all()

        wm.is_window_valid.assert_called_once_with(1001, 10)
        wm.set_topmost.assert_not_called()
        self.assertFalse(state.is_managed(1001))
        self.assertEqual(state.get_hwnds(), [])
        tray.notify.assert_not_called()

    def test_on_unpin_window_invalid_handle_removes_record_without_set_topmost(self):
        wm = Mock()
        wm.is_window_valid.return_value = False
        self.main._window_manager = wm

        tray = Mock()
        state = get_state()
        state.set_tray(tray)
        state.add_hwnd(1001, pid=42)

        with self.assertLogs(self.main.log, level="WARNING"):
            self.main.on_unpin_window(1001)

        wm.is_window_valid.assert_called_once_with(1001, 42)
        wm.set_topmost.assert_not_called()
        self.assertFalse(state.is_managed(1001))
        tray.notify.assert_not_called()

    def test_on_unpin_window_validation_exception_preserves_record_and_skips_action(self):
        wm = Mock()
        wm.is_window_valid.side_effect = RuntimeError("probe failed")
        self.main._window_manager = wm

        tray = Mock()
        state = get_state()
        state.set_tray(tray)
        state.add_hwnd(1002, pid=43)

        with self.assertLogs(self.main.log, level="WARNING"):
            self.main.on_unpin_window(1002)

        wm.is_window_valid.assert_called_once_with(1002, 43)
        wm.set_topmost.assert_not_called()
        self.assertTrue(state.is_managed(1002))
        tray.notify.assert_not_called()

    def test_on_clear_all_runtime_error_isolated_and_continues_remaining(self):
        def fake_set(hwnd, topmost):
            if hwnd == 2001:
                raise RuntimeError("unexpected failure")
            return True

        wm = Mock()
        wm.is_window_valid.return_value = True
        wm.set_topmost.side_effect = fake_set
        self.main._window_manager = wm

        tray = Mock()
        state = get_state()
        state.set_tray(tray)
        state.add_hwnd(2001, pid=11)
        state.add_hwnd(2002, pid=22)

        with self.assertLogs(self.main.log, level="INFO"):
            self.main.on_clear_all()

        self.assertEqual(
            [c.args for c in wm.set_topmost.call_args_list],
            [(2001, False), (2002, False)],
        )
        self.assertTrue(state.is_managed(2001))
        self.assertFalse(state.is_managed(2002))
        tray.notify.assert_called_once_with(
            i18n.t("notifications.unpin_failed"),
            i18n.t("notifications.unpin_failed_count", count=1),
            force=True,
        )

    def test_on_quit_stops_listener_before_clear_all_and_close(self):
        events = []

        listener = Mock()
        listener.stop.side_effect = lambda: events.append("listener.stop")

        wm = Mock()
        wm.is_window_valid.side_effect = lambda hwnd, pid: (
            events.append(("is_window_valid", hwnd, pid)) or True
        )
        wm.set_topmost.side_effect = lambda hwnd, on: (
            events.append(("set_topmost", hwnd, on)) or True
        )
        wm.close.side_effect = lambda: events.append("wm.close")

        self.main._hotkey_listener = listener
        self.main._window_manager = wm

        state = get_state()
        state.add_hwnd(3001, pid=31)

        with self.assertLogs(self.main.log, level="INFO"):
            self.main.on_quit()

        self.assertEqual(
            events,
            [
                "listener.stop",
                ("is_window_valid", 3001, 31),
                ("is_window_valid", 3001, 31),
                ("set_topmost", 3001, False),
                "wm.close",
            ],
        )
        self.assertEqual(state.get_hwnds(), [])

    def test_on_quit_continues_when_first_window_raises_runtime_error(self):
        events = []

        listener = Mock()
        listener.stop.side_effect = lambda: events.append("listener.stop")

        def fake_set(hwnd, on):
            events.append(("set_topmost", hwnd, on))
            if hwnd == 4001:
                raise RuntimeError("boom")
            return True

        wm = Mock()
        wm.is_window_valid.return_value = True
        wm.set_topmost.side_effect = fake_set
        wm.close.side_effect = lambda: events.append("wm.close")

        self.main._hotkey_listener = listener
        self.main._window_manager = wm

        state = get_state()
        state.add_hwnd(4001, pid=41)
        state.add_hwnd(4002, pid=42)

        with self.assertLogs(self.main.log, level="INFO"):
            self.main.on_quit()

        self.assertEqual(
            events,
            [
                "listener.stop",
                ("set_topmost", 4001, False),
                ("set_topmost", 4002, False),
                "wm.close",
            ],
        )
        self.assertTrue(state.is_managed(4001))
        self.assertFalse(state.is_managed(4002))

    def test_on_quit_isolates_listener_stop_exception(self):
        listener = Mock()
        listener.stop.side_effect = RuntimeError("listener stop error")

        wm = Mock()
        wm.is_window_valid.return_value = True
        wm.set_topmost.return_value = True

        self.main._hotkey_listener = listener
        self.main._window_manager = wm

        state = get_state()
        state.add_hwnd(5001, pid=51)

        with self.assertLogs(self.main.log, level="INFO"):
            self.main.on_quit()

        listener.stop.assert_called_once()
        wm.set_topmost.assert_called_once_with(5001, False)
        wm.close.assert_called_once()
        self.assertEqual(state.get_hwnds(), [])


class TestTrayOnQuitClickSafety(unittest.TestCase):
    """托盘退出点击回调在 on_quit 抛异常时仍保证调用 icon.stop。"""

    @classmethod
    def setUpClass(cls):
        gc.collect()

    def setUp(self):
        i18n.init("zh_CN")
        self.trays = []

    def tearDown(self):
        for tray in self.trays:
            _cleanup_tray(tray)
        i18n.init("zh_CN")

    def test_on_quit_click_calls_icon_stop_when_on_quit_raises(self):
        import ui.tray_app as tray_app_mod

        stopped = threading.Event()
        spawned = []
        real_thread = threading.Thread

        def capture_thread(*args, **kwargs):
            t = real_thread(*args, **kwargs)
            spawned.append(t)
            return t

        def failing_on_quit():
            raise RuntimeError("quit callback crashed")

        tray, icon = _make_tray(on_quit=failing_on_quit)
        self.trays.append(tray)
        icon.stop.side_effect = lambda: stopped.set()

        with (
            patch.object(tray_app_mod.threading, "Thread", side_effect=capture_thread),
            self.assertLogs(tray_app_mod.log, level="ERROR"),
        ):
            tray._on_quit_click(icon, None)
            self.assertTrue(stopped.wait(timeout=3.0), "icon.stop was not called")
            for t in spawned:
                t.join(timeout=3.0)
                self.assertFalse(t.is_alive())

        icon.stop.assert_called_once()

    def test_on_quit_click_runs_on_quit_before_icon_stop(self):
        import ui.tray_app as tray_app_mod

        events = []
        stopped = threading.Event()
        spawned = []
        real_thread = threading.Thread

        def capture_thread(*args, **kwargs):
            t = real_thread(*args, **kwargs)
            spawned.append(t)
            return t

        def normal_on_quit():
            events.append("on_quit")

        tray, icon = _make_tray(on_quit=normal_on_quit)
        self.trays.append(tray)

        def fake_stop():
            events.append("icon.stop")
            stopped.set()

        icon.stop.side_effect = fake_stop

        with patch.object(tray_app_mod.threading, "Thread", side_effect=capture_thread):
            tray._on_quit_click(icon, None)
            self.assertTrue(stopped.wait(timeout=3.0), "icon.stop was not called")
            for t in spawned:
                t.join(timeout=3.0)
                self.assertFalse(t.is_alive())

        self.assertEqual(events, ["on_quit", "icon.stop"])


if __name__ == "__main__":
    unittest.main()
