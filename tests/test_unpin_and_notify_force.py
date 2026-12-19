"""
test_unpin_and_notify_force.py  —  取消置顶失败反馈与错误通知不受开关拦截回归测试
"""

import gc
import os
import shutil
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import config_manager
from core import i18n
from core.app_state import get_state, reset_state


def _make_tray():
    """构造不依赖系统托盘/显示器的 TrayApp 实例。"""
    from ui.tray_app import TrayApp

    fake_icon = Mock()
    fake_icon.HAS_NOTIFICATION = True
    with patch("ui.tray_app.pystray.Icon", return_value=fake_icon):
        tray = TrayApp()
    return tray, fake_icon


def _cleanup_tray(tray):
    if tray._on_config_changed in config_manager._change_callbacks:
        config_manager._change_callbacks.remove(tray._on_config_changed)
    if tray._on_language_changed in i18n._change_callbacks:
        i18n._change_callbacks.remove(tray._on_language_changed)


class TestUnpinFailureAndClearAll(unittest.TestCase):
    """取消单个/全部置顶失败时的用户通知与 managed 状态回归测试。"""

    @classmethod
    def setUpClass(cls):
        gc.collect()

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

    def test_on_unpin_window_false_notifies_failure_and_keeps_managed(self):
        wm = Mock()
        wm.set_topmost.return_value = False
        self.main._window_manager = wm

        tray = Mock()
        state = get_state()
        state.set_tray(tray)
        state.add_hwnd(1001, pid=42)

        with self.assertLogs(self.main.log, level="WARNING"):
            self.main.on_unpin_window(1001)

        wm.set_topmost.assert_called_once_with(1001, False)
        self.assertTrue(state.is_managed(1001))
        tray.notify.assert_called_once_with(
            i18n.t("notifications.unpin_failed"), "", force=True
        )

    def test_on_clear_all_partial_failure_notifies_failed_not_all_unpinned(self):
        wm = Mock()
        wm.set_topmost.side_effect = lambda hwnd, topmost: hwnd == 1001
        self.main._window_manager = wm

        tray = Mock()
        state = get_state()
        state.set_tray(tray)
        state.add_hwnd(1001, pid=10)
        state.add_hwnd(1002, pid=20)

        with self.assertLogs(self.main.log, level="INFO"):
            self.main.on_clear_all()

        self.assertFalse(state.is_managed(1001))
        self.assertTrue(state.is_managed(1002))
        tray.notify.assert_called_once_with(
            i18n.t("notifications.unpin_failed"),
            i18n.t("notifications.unpin_failed_count", count=1),
            force=True,
        )
        # 确认未发 all_unpinned
        self.assertNotEqual(
            tray.notify.call_args.args[0], i18n.t("notifications.all_unpinned")
        )

    def test_on_clear_all_permission_error_counts_as_failure(self):
        def fake_set(hwnd, topmost):
            if hwnd == 2002:
                raise PermissionError("access denied")
            return True

        wm = Mock()
        wm.set_topmost.side_effect = fake_set
        self.main._window_manager = wm

        tray = Mock()
        state = get_state()
        state.set_tray(tray)
        state.add_hwnd(2001, pid=11)
        state.add_hwnd(2002, pid=22)

        with self.assertLogs(self.main.log, level="INFO"):
            self.main.on_clear_all()

        self.assertFalse(state.is_managed(2001))
        self.assertTrue(state.is_managed(2002))
        tray.notify.assert_called_once_with(
            i18n.t("notifications.unpin_failed"),
            i18n.t("notifications.unpin_failed_count", count=1),
            force=True,
        )

    def test_on_clear_all_all_succeed_notifies_all_unpinned(self):
        wm = Mock()
        wm.set_topmost.return_value = True
        self.main._window_manager = wm

        tray = Mock()
        state = get_state()
        state.set_tray(tray)
        state.add_hwnd(3001, pid=31)
        state.add_hwnd(3002, pid=32)

        with self.assertLogs(self.main.log, level="INFO"):
            self.main.on_clear_all()

        self.assertEqual(state.get_hwnds(), [])
        tray.notify.assert_called_once_with(
            i18n.t("notifications.all_unpinned"),
            i18n.t("notifications.windows_restored"),
        )


class TestTrayNotifyForceFlag(unittest.TestCase):
    """notify_on_topmost 开关仅拦截普通成功通知，force=True 错误通知始终到达 icon.notify。"""

    @classmethod
    def setUpClass(cls):
        gc.collect()

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.config_file = os.path.join(self.temp_dir, "config.json")
        self.original_path = config_manager._config_path
        config_manager._config_path = lambda: self.config_file
        config_manager._config_cache = None
        i18n.init("zh_CN")
        self.trays = []

    def tearDown(self):
        for tray in self.trays:
            _cleanup_tray(tray)
        config_manager._config_path = self.original_path
        config_manager._config_cache = None
        i18n.init("zh_CN")
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_notify_on_topmost_false_blocks_normal_but_allows_force(self):
        cfg = config_manager.AppConfig(notify_on_topmost=False)
        self.assertTrue(config_manager.save(cfg))

        tray, icon = _make_tray()
        self.trays.append(tray)

        tray.notify("已置顶", "窗口A")
        icon.notify.assert_not_called()

        tray.notify("取消置顶失败", "1 个窗口未能取消置顶", force=True)
        icon.notify.assert_called_once_with("1 个窗口未能取消置顶", "取消置顶失败")

    def test_notify_on_topmost_true_allows_both_normal_and_force(self):
        cfg = config_manager.AppConfig(notify_on_topmost=True)
        self.assertTrue(config_manager.save(cfg))

        tray, icon = _make_tray()
        self.trays.append(tray)

        tray.notify("已置顶", "窗口A")
        tray.notify("取消置顶失败", "", force=True)

        self.assertEqual(icon.notify.call_count, 2)
        icon.notify.assert_any_call("窗口A", "已置顶")
        icon.notify.assert_any_call("", "取消置顶失败")

    def test_unpin_failed_locale_keys_exist_and_fit_limits(self):
        for lang in ("zh_CN", "en"):
            i18n.init(lang)
            title = i18n.t("notifications.unpin_failed")
            self.assertNotEqual(title, "notifications.unpin_failed")
            self.assertLess(len(title), 64)

            msg = i18n.t("notifications.unpin_failed_count", count=2)
            self.assertNotEqual(msg, "notifications.unpin_failed_count")
            self.assertIn("2", msg)
            self.assertLess(len(msg), 256)


if __name__ == "__main__":
    unittest.main()
