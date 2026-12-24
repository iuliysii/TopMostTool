"""第七轮审计回归测试：托盘切换开机自启遇到非权限异常时通知用户并刷新菜单。"""

import contextlib
import gc
import importlib
import os
import sys
import threading
import types
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import config_manager
from core import i18n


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


def _pil_and_pystray_stubs():
    """最小 PIL 与 pystray stub，支持无可选 GUI 依赖环境导入 ui.tray_app。"""
    pil_mod = types.ModuleType("PIL")
    image_mod = types.ModuleType("PIL.Image")
    image_draw_mod = types.ModuleType("PIL.ImageDraw")

    class _FakeImage:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def convert(self, *args, **kwargs):
            return self

        def resize(self, *args, **kwargs):
            return self

        def getchannel(self, *args, **kwargs):
            return types.SimpleNamespace(point=lambda fn: self)

        def putalpha(self, *args, **kwargs):
            return None

    image_mod.Image = _FakeImage
    image_mod.open = lambda *args, **kwargs: _FakeImage()
    image_mod.new = lambda *args, **kwargs: _FakeImage()
    image_draw_mod.Draw = lambda img: Mock()
    pil_mod.Image = image_mod
    pil_mod.ImageDraw = image_draw_mod

    pystray_mod = types.ModuleType("pystray")

    class _FakeMenu:
        SEPARATOR = object()

        def __init__(self, *items):
            self.items = items

    pystray_mod.Menu = _FakeMenu
    pystray_mod.MenuItem = lambda *args, **kwargs: (args, kwargs)
    pystray_mod.Icon = Mock()

    return {
        "PIL": pil_mod,
        "PIL.Image": image_mod,
        "PIL.ImageDraw": image_draw_mod,
        "pystray": pystray_mod,
    }


@contextlib.contextmanager
def _tray_app_context():
    """优先使用已安装依赖并 patch pystray.Icon；若缺少 PIL/pystray 则注入 stub。"""
    try:
        import ui.tray_app as tray_app_mod
    except ModuleNotFoundError as exc:
        if exc.name not in ("PIL", "pystray"):
            raise
        with _load_module_with_stubs("ui.tray_app", _pil_and_pystray_stubs()) as tray_app_mod:
            yield tray_app_mod
        return
    yield tray_app_mod


def _cleanup_tray(tray):
    if tray._on_config_changed in config_manager._change_callbacks:
        config_manager._change_callbacks.remove(tray._on_config_changed)
    if tray._on_language_changed in i18n._change_callbacks:
        i18n._change_callbacks.remove(tray._on_language_changed)


class TestTrayToggleAutostartFeedback(unittest.TestCase):
    """托盘切换开机自启在非权限异常、权限异常和成功路径下的通知与菜单刷新行为。"""

    @classmethod
    def setUpClass(cls):
        gc.collect()

    def setUp(self):
        self.original_cache = config_manager._config_cache
        config_manager._config_cache = config_manager.AppConfig(notify_on_topmost=False)
        i18n.init("zh_CN")
        self.trays = []

    def tearDown(self):
        for tray in self.trays:
            _cleanup_tray(tray)
        config_manager._config_cache = self.original_cache
        i18n.init("zh_CN")

    def _make_tray(self, tray_app_mod):
        fake_icon = Mock()
        fake_icon.HAS_NOTIFICATION = True
        with patch.object(tray_app_mod.pystray, "Icon", return_value=fake_icon):
            tray = tray_app_mod.TrayApp()
        self.trays.append(tray)
        return tray, fake_icon

    def _run_toggle_and_wait(self, tray_app_mod, tray, icon):
        spawned = []
        real_thread = threading.Thread

        def capture_thread(*args, **kwargs):
            thread = real_thread(*args, **kwargs)
            spawned.append(thread)
            return thread

        with patch.object(tray_app_mod.threading, "Thread", side_effect=capture_thread):
            tray._toggle_autostart(icon, None)

        self.assertEqual(len(spawned), 1)
        for thread in spawned:
            thread.join(timeout=3.0)
            self.assertFalse(thread.is_alive(), "_toggle_autostart worker did not finish in time")

    def test_toggle_autostart_oserror_notifies_force_and_updates_menu(self):
        with _tray_app_context() as tray_app_mod:
            tray, icon = self._make_tray(tray_app_mod)
            with (
                patch.object(config_manager, "get_autostart", return_value=False),
                patch.object(config_manager, "set_autostart", side_effect=OSError("registry write failed")),
                patch.object(tray, "notify", wraps=tray.notify) as notify_spy,
                self.assertLogs(tray_app_mod.log, level="ERROR") as logs,
            ):
                self._run_toggle_and_wait(tray_app_mod, tray, icon)

            expected_title = i18n.t("tray.autostart")
            expected_msg = i18n.t("notifications.autostart_failed")
            notify_spy.assert_called_once_with(expected_title, expected_msg, force=True)
            icon.notify.assert_called_once_with(expected_msg, expected_title)
            icon.update_menu.assert_called_once()
            self.assertIn("切换自启失败", "\n".join(logs.output))

    def test_toggle_autostart_permission_error_uses_permission_denied_notification(self):
        with _tray_app_context() as tray_app_mod:
            tray, icon = self._make_tray(tray_app_mod)
            with (
                patch.object(config_manager, "get_autostart", return_value=False),
                patch.object(config_manager, "set_autostart", side_effect=PermissionError("access denied")),
                patch.object(tray, "notify", wraps=tray.notify) as notify_spy,
            ):
                self._run_toggle_and_wait(tray_app_mod, tray, icon)

            expected_title = i18n.t("notifications.permission_denied")
            expected_msg = i18n.t("notifications.run_as_admin")
            notify_spy.assert_called_once_with(expected_title, expected_msg, force=True)
            icon.notify.assert_called_once_with(expected_msg, expected_title)

    def test_toggle_autostart_success_updates_menu_without_error_notification(self):
        with _tray_app_context() as tray_app_mod:
            tray, icon = self._make_tray(tray_app_mod)
            with (
                patch.object(config_manager, "get_autostart", return_value=False),
                patch.object(config_manager, "set_autostart", return_value=True) as set_mock,
                patch.object(tray, "notify", wraps=tray.notify) as notify_spy,
            ):
                self._run_toggle_and_wait(tray_app_mod, tray, icon)

            set_mock.assert_called_once_with(True)
            icon.update_menu.assert_called_once()
            notify_spy.assert_not_called()
            icon.notify.assert_not_called()

    def test_autostart_failed_locale_keys_exist_and_fit_win32_limits(self):
        for lang in ("zh_CN", "en"):
            i18n.init(lang)
            title = i18n.t("tray.autostart")
            msg = i18n.t("notifications.autostart_failed")
            self.assertNotEqual(title, "tray.autostart")
            self.assertNotEqual(msg, "notifications.autostart_failed")
            self.assertLess(len(title), 64, f"{lang}:tray.autostart")
            self.assertLess(len(msg), 256, f"{lang}:notifications.autostart_failed")


if __name__ == "__main__":
    unittest.main()
