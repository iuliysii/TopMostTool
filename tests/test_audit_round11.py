"""第十一轮审计回归测试：on_clear_all 循环内逐窗口即时复核句柄有效性。"""

import os
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import i18n
from core.app_state import get_state, reset_state


class TestClearAllPerWindowValidation(unittest.TestCase):
    """on_clear_all 在循环内对每个窗口操作前即时复核有效性，与 on_unpin_window 对齐。"""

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

    def test_validation_exception_skips_set_topmost_keeps_record_and_counts_failed(self):
        wm = Mock()
        wm.is_window_valid.side_effect = RuntimeError("probe failed")
        self.main._window_manager = wm

        tray = Mock()
        state = get_state()
        state.set_tray(tray)
        state.add_hwnd(1001, pid=41)

        with self.assertLogs(self.main.log, level="WARNING"):
            self.main.on_clear_all()

        wm.set_topmost.assert_not_called()
        self.assertTrue(state.is_managed(1001))
        tray.notify.assert_called_once_with(
            i18n.t("notifications.unpin_failed"),
            i18n.t("notifications.unpin_failed_count", count=1),
            force=True,
        )

    def test_validation_none_skips_set_topmost_keeps_record_and_counts_failed(self):
        wm = Mock()
        wm.is_window_valid.return_value = None
        self.main._window_manager = wm

        tray = Mock()
        state = get_state()
        state.set_tray(tray)
        state.add_hwnd(1002, pid=42)

        with self.assertLogs(self.main.log, level="WARNING"):
            self.main.on_clear_all()

        wm.set_topmost.assert_not_called()
        self.assertTrue(state.is_managed(1002))
        tray.notify.assert_called_once_with(
            i18n.t("notifications.unpin_failed"),
            i18n.t("notifications.unpin_failed_count", count=1),
            force=True,
        )

    def test_second_window_invalidated_during_first_unpin_is_skipped_and_removed(self):
        second_valid = True

        def fake_is_valid(hwnd, pid):
            if hwnd == 2001:
                return pid == 21
            if hwnd == 2002:
                return second_valid and pid == 22
            return False

        def fake_set_topmost(hwnd, topmost):
            nonlocal second_valid
            if hwnd == 2001:
                second_valid = False
                return True
            return True

        wm = Mock()
        wm.is_window_valid.side_effect = fake_is_valid
        wm.set_topmost.side_effect = fake_set_topmost
        self.main._window_manager = wm

        tray = Mock()
        state = get_state()
        state.set_tray(tray)
        state.add_hwnd(2001, pid=21)
        state.add_hwnd(2002, pid=22)

        with self.assertLogs(self.main.log, level="INFO"):
            self.main.on_clear_all()

        wm.set_topmost.assert_called_once_with(2001, False)
        self.assertFalse(state.is_managed(2001))
        self.assertFalse(state.is_managed(2002))
        self.assertEqual(state.get_hwnds(), [])
        tray.notify.assert_called_once_with(
            i18n.t("notifications.all_unpinned"),
            i18n.t("notifications.windows_restored"),
        )

    def test_pid_zero_refreshes_pid_and_still_unpins_when_pid_remains_zero(self):
        wm = Mock()
        wm.get_window_pid.side_effect = lambda hwnd: 777 if hwnd == 3001 else 0
        wm.is_window_valid.return_value = True
        wm.set_topmost.return_value = True
        self.main._window_manager = wm

        tray = Mock()
        state = get_state()
        state.set_tray(tray)
        state.add_hwnd(3001, pid=0)
        state.add_hwnd(3002, pid=0)

        with self.assertLogs(self.main.log, level="INFO"):
            self.main.on_clear_all()

        wm.get_window_pid.assert_any_call(3001)
        wm.get_window_pid.assert_any_call(3002)
        wm.is_window_valid.assert_any_call(3001, 777)
        wm.is_window_valid.assert_any_call(3002, 0)
        self.assertEqual(
            [c.args for c in wm.set_topmost.call_args_list],
            [(3001, False), (3002, False)],
        )
        self.assertEqual(state.get_hwnds(), [])


if __name__ == "__main__":
    unittest.main()
