"""
test_tray_topmost_submenu.py  —  托盘「已置顶窗口」子菜单标签回归测试
"""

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


class TestTrayTopmostSubmenuLabels(unittest.TestCase):
    """托盘已置顶子菜单对空/空格标题使用本地化兜底文案，有标题保持原样。"""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.config_file = os.path.join(self.temp_dir, "config.json")
        self.original_path = config_manager._config_path
        config_manager._config_path = lambda: self.config_file
        config_manager._config_cache = config_manager.AppConfig()
        reset_state()
        i18n.init("zh_CN")
        self.trays = []

    def tearDown(self):
        for tray in self.trays:
            if tray._on_config_changed in config_manager._change_callbacks:
                config_manager._change_callbacks.remove(tray._on_config_changed)
            if tray._on_language_changed in i18n._change_callbacks:
                i18n._change_callbacks.remove(tray._on_language_changed)
        reset_state()
        config_manager._config_path = self.original_path
        config_manager._config_cache = None
        i18n.init("zh_CN")
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _make_tray(self, topmost_windows, managed_hwnds, is_topmost=True):
        from ui.tray_app import TrayApp

        fake_icon = Mock()
        fake_icon.HAS_NOTIFICATION = True
        with patch("ui.tray_app.pystray.Icon", return_value=fake_icon):
            tray = TrayApp()
        self.trays.append(tray)

        fake_wm = Mock()
        fake_wm.is_window_valid.return_value = True
        if isinstance(is_topmost, BaseException):
            fake_wm.is_topmost.side_effect = is_topmost
            fake_wm.query_topmost.return_value = None
        elif callable(is_topmost):
            fake_wm.is_topmost.side_effect = is_topmost
            fake_wm.query_topmost.side_effect = is_topmost
        else:
            fake_wm.is_topmost.return_value = is_topmost
            fake_wm.query_topmost.return_value = is_topmost
        fake_wm.get_topmost_windows.return_value = topmost_windows
        tray._window_manager = fake_wm

        reset_state()
        state = get_state()
        for hwnd in managed_hwnds:
            state.add_hwnd(hwnd, pid=9999)
        return tray

    def _submenu_labels(self, tray):
        top_items = list(tray._generate_topmost_submenu())
        self.assertEqual(len(top_items), 1)
        return [sub.text for sub in top_items[0].submenu.items]

    def test_empty_and_whitespace_title_use_localized_fallback(self):
        for lang, expected_fallback in (
            ("zh_CN", "（无标题窗口）"),
            ("en", "(Untitled window)"),
        ):
            i18n.init(lang)
            self.assertEqual(i18n.t("tray.untitled_window"), expected_fallback)

            for raw_title in ("", "   ", "\t\n "):
                tray = self._make_tray(
                    topmost_windows=[{"hwnd": 101, "title": raw_title, "pid": 9999}],
                    managed_hwnds=[101],
                )
                self.assertEqual(
                    self._submenu_labels(tray),
                    [f"📌 {expected_fallback}"],
                    f"lang={lang}, raw_title={raw_title!r}",
                )

    def test_titled_windows_unchanged_and_long_titles_truncated(self):
        i18n.init("zh_CN")
        long_title = "A" * 35
        tray = self._make_tray(
            topmost_windows=[
                {"hwnd": 101, "title": "Notepad", "pid": 9999},
                {"hwnd": 102, "title": long_title, "pid": 9999},
                {"hwnd": 103, "title": "", "pid": 9999},
            ],
            managed_hwnds=[101, 102, 103],
        )
        self.assertEqual(
            self._submenu_labels(tray),
            [
                "📌 Notepad",
                f"📌 {'A' * 30}...",
                "📌 （无标题窗口）",
            ],
        )

    def test_multiple_untitled_windows_distinguished_by_hwnd_and_unmanaged_excluded(self):
        for lang, fallback in (
            ("zh_CN", "（无标题窗口）"),
            ("en", "(Untitled window)"),
        ):
            i18n.init(lang)
            tray = self._make_tray(
                topmost_windows=[
                    {"hwnd": 101, "title": "", "pid": 9999},
                    {"hwnd": 202, "title": "   ", "pid": 9999},
                    {"hwnd": 303, "title": "Editor", "pid": 9999},
                    {"hwnd": 999, "title": "", "pid": 9999},  # 未受管，不应进入子菜单
                ],
                managed_hwnds=[101, 202, 303],
            )
            self.assertEqual(
                self._submenu_labels(tray),
                [
                    f"📌 {fallback} #101",
                    f"📌 {fallback} #202",
                    "📌 Editor",
                ],
                lang,
            )

    def test_managed_window_missing_from_enumeration_kept_when_still_topmost(self):
        i18n.init("zh_CN")
        tray = self._make_tray(
            topmost_windows=[],
            managed_hwnds=[101],
            is_topmost=True,
        )
        self.assertEqual(
            self._submenu_labels(tray),
            ["📌 （无标题窗口）"],
        )
        state = get_state()
        self.assertEqual(state.managed_hwnds, {101})
        self.assertTrue(state.has_topmost())

    def test_managed_window_removed_when_externally_unpinned(self):
        i18n.init("zh_CN")
        tray = self._make_tray(
            topmost_windows=[],
            managed_hwnds=[101],
            is_topmost=False,
        )
        state = get_state()
        state_changed_cb = Mock()
        state.on_state_changed = state_changed_cb

        self.assertEqual(
            self._submenu_labels(tray),
            [i18n.t("tray.no_topmost_windows")],
        )
        self.assertEqual(state.managed_hwnds, set())
        self.assertFalse(state.has_topmost())
        state_changed_cb.assert_called_with(False)

    def test_managed_window_kept_and_listed_when_is_topmost_raises(self):
        i18n.init("zh_CN")
        tray = self._make_tray(
            topmost_windows=[],
            managed_hwnds=[101],
            is_topmost=RuntimeError("query failed"),
        )
        self.assertEqual(
            self._submenu_labels(tray),
            ["📌 （无标题窗口）"],
        )
        state = get_state()
        self.assertEqual(state.managed_hwnds, {101})
        self.assertTrue(state.has_topmost())


if __name__ == "__main__":
    unittest.main()
