"""
test_tray_dialog_and_save.py  —  对话框无超时/防重入与配置落盘失败反馈回归测试
"""

import gc
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import config_manager
from core import i18n
from core.app_state import get_state, reset_state


def _make_tray(on_hotkey_change=None):
    """构造不依赖系统托盘/显示器的 TrayApp 实例。"""
    from ui.tray_app import TrayApp

    fake_icon = Mock()
    fake_icon.HAS_NOTIFICATION = True
    with patch("ui.tray_app.pystray.Icon", return_value=fake_icon):
        tray = TrayApp(on_hotkey_change=on_hotkey_change)
    return tray, fake_icon


def _cleanup_tray(tray):
    if tray._on_config_changed in config_manager._change_callbacks:
        config_manager._change_callbacks.remove(tray._on_config_changed)
    if tray._on_language_changed in i18n._change_callbacks:
        i18n._change_callbacks.remove(tray._on_language_changed)


class _DummyListener:
    """可记录 update_hotkey 调用、支持指定某次调用失败的轻量监听器替身。"""

    def __init__(self, hotkey="ctrl+space", fail_on=None):
        self._hotkey = hotkey
        self.fail_on = set(fail_on or ())
        self.calls = []

    @property
    def hotkey(self):
        return self._hotkey

    def update_hotkey(self, new_hotkey):
        self.calls.append(new_hotkey)
        if new_hotkey in self.fail_on:
            raise RuntimeError(f"failed to register {new_hotkey}")
        self._hotkey = new_hotkey


class TestTrayDialogNoTimeoutAndReentrancy(unittest.TestCase):
    """设置/快捷键对话框不设超时限制，且打开期间防止重复弹出、关闭或异常后释放锁。"""

    @classmethod
    def setUpClass(cls):
        # 提前在主线程回收前序 tkinter 测试残留对象，避免子线程触发 GC 引起 Tcl 跨线程崩溃
        gc.collect()

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.config_file = os.path.join(self.temp_dir, "config.json")
        self.original_path = config_manager._config_path
        config_manager._config_path = lambda: self.config_file
        config_manager._config_cache = None
        i18n.init("zh_CN")
        cfg = config_manager.AppConfig(hotkey="ctrl+space")
        self.assertTrue(config_manager.save(cfg))
        self.trays = []

    def tearDown(self):
        for tray in self.trays:
            _cleanup_tray(tray)
        config_manager._config_path = self.original_path
        config_manager._config_cache = None
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _create_tray(self, on_hotkey_change=None):
        tray, icon = _make_tray(on_hotkey_change=on_hotkey_change)
        self.trays.append(tray)
        return tray, icon

    def _wait_dialog_done(self, tray, timeout=3.0):
        acquired = tray._dialog_lock.acquire(timeout=timeout)
        self.assertTrue(acquired, "dialog thread did not finish and release lock in time")
        tray._dialog_lock.release()

    def test_show_settings_has_no_timeout_and_applies_result(self):
        received = []
        done = threading.Event()

        def on_hotkey(hk):
            received.append(hk)

        tray, icon = self._create_tray(on_hotkey_change=on_hotkey)
        icon.update_menu.side_effect = lambda: done.set()
        captured_kwargs = {}

        def fake_run(cmd, **kwargs):
            captured_kwargs.update(kwargs)
            # 模拟设置子进程落盘新快捷键并正常退出
            with open(self.config_file, "w", encoding="utf-8") as f:
                json.dump(config_manager.AppConfig(hotkey="ctrl+f9").to_dict(), f)
            return subprocess.CompletedProcess(
                cmd, 0, stdout=json.dumps({"saved": True, "hotkey": "ctrl+f9"}) + "\n", stderr=""
            )

        with patch("ui.tray_app.subprocess.run", side_effect=fake_run):
            tray._show_settings(icon, None)
            self.assertTrue(done.wait(timeout=3.0))
            self._wait_dialog_done(tray)

        self.assertIsNone(captured_kwargs.get("timeout"))
        self.assertEqual(received, ["ctrl+f9"])
        icon.update_menu.assert_called()

    def test_show_hotkey_settings_has_no_timeout_and_applies_result(self):
        received = []
        done = threading.Event()

        tray, icon = self._create_tray(on_hotkey_change=received.append)
        icon.update_menu.side_effect = lambda: done.set()
        captured_kwargs = {}

        def fake_run(cmd, **kwargs):
            captured_kwargs.update(kwargs)
            return subprocess.CompletedProcess(
                cmd, 0, stdout=json.dumps({"hotkey": "ctrl+f12"}) + "\n", stderr=""
            )

        with patch("ui.tray_app.subprocess.run", side_effect=fake_run):
            tray._show_hotkey_settings(icon, None)
            self.assertTrue(done.wait(timeout=3.0))
            self._wait_dialog_done(tray)

        self.assertIsNone(captured_kwargs.get("timeout"))
        self.assertEqual(received, ["ctrl+f12"])
        icon.update_menu.assert_called_once()

    def test_dialog_reentrancy_blocks_duplicate_until_closed(self):
        tray, icon = self._create_tray(on_hotkey_change=Mock())
        started = threading.Event()
        allow_exit = threading.Event()
        calls = []

        def fake_run(cmd, **kwargs):
            calls.append(cmd)
            started.set()
            allow_exit.wait(timeout=3.0)
            return subprocess.CompletedProcess(
                cmd, 0, stdout=json.dumps({"hotkey": None}) + "\n", stderr=""
            )

        with patch("ui.tray_app.subprocess.run", side_effect=fake_run):
            tray._show_settings(icon, None)
            self.assertTrue(started.wait(timeout=3.0))

            # 对话框尚未关闭时，重复点击设置或快捷键均应被忽略
            tray._show_settings(icon, None)
            tray._show_hotkey_settings(icon, None)
            self.assertEqual(len(calls), 1)

            allow_exit.set()
            self._wait_dialog_done(tray)

            # 关闭后可正常再次打开
            started.clear()
            tray._show_hotkey_settings(icon, None)
            self.assertTrue(started.wait(timeout=3.0))
            self._wait_dialog_done(tray)

        self.assertEqual(len(calls), 2)

    def test_dialog_lock_released_when_subprocess_fails(self):
        tray, icon = self._create_tray(on_hotkey_change=Mock())
        calls = []

        def fail_once(cmd, **kwargs):
            calls.append(cmd)
            if len(calls) == 1:
                raise OSError("spawn failed")
            return subprocess.CompletedProcess(
                cmd, 0, stdout=json.dumps({"hotkey": None}) + "\n", stderr=""
            )

        with patch("ui.tray_app.subprocess.run", side_effect=fail_once):
            tray._show_settings(icon, None)
            self._wait_dialog_done(tray)

            # 首次异常后锁已释放，第二次调用仍可启动
            tray._show_hotkey_settings(icon, None)
            self._wait_dialog_done(tray)

        self.assertEqual(len(calls), 2)


class TestConfigSaveFailureFeedback(unittest.TestCase):
    """快捷键与语言配置落盘失败时不能静默吞掉：需如实记错、通知用户并保持一致。"""

    @classmethod
    def setUpClass(cls):
        gc.collect()

    def setUp(self):
        import main

        self.main = main
        self.temp_dir = tempfile.mkdtemp()
        self.config_file = os.path.join(self.temp_dir, "config.json")
        self.blocker = os.path.join(self.temp_dir, "blocker")
        with open(self.blocker, "w", encoding="utf-8") as f:
            f.write("x")
        self.unwritable_file = os.path.join(self.blocker, "sub", "config.json")

        self.original_path = config_manager._config_path
        self.original_listener = main._hotkey_listener
        config_manager._config_path = lambda: self.config_file
        config_manager._config_cache = None
        reset_state()
        i18n.init("zh_CN")
        self.trays = []

    def tearDown(self):
        for tray in self.trays:
            _cleanup_tray(tray)
        self.main._hotkey_listener = self.original_listener
        reset_state()
        config_manager._config_path = self.original_path
        config_manager._config_cache = None
        i18n.init("zh_CN")
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_on_hotkey_change_save_failure_notifies_logs_and_rolls_back(self):
        config_manager._config_path = lambda: self.unwritable_file
        config_manager._config_cache = config_manager.AppConfig(hotkey="ctrl+space")

        listener = _DummyListener(hotkey="ctrl+space")
        self.main._hotkey_listener = listener
        tray = Mock()
        get_state().set_tray(tray)

        with self.assertLogs(self.main.log, level="INFO") as logs:
            self.main.on_hotkey_change("ctrl+f9")

        self.assertEqual(config_manager.get().hotkey, "ctrl+space")
        self.assertEqual(listener.hotkey, "ctrl+space")
        self.assertEqual(listener.calls, ["ctrl+f9", "ctrl+space"])
        tray.notify.assert_called_once_with(
            i18n.t("settings.hotkey_section"), i18n.t("settings.save_failed"), force=True
        )
        joined = "\n".join(logs.output)
        self.assertIn("保存失败", joined)
        self.assertNotIn("快捷键已更新为", joined)

    def test_on_hotkey_change_save_success_persists_and_logs(self):
        cfg = config_manager.AppConfig(hotkey="ctrl+space")
        self.assertTrue(config_manager.save(cfg))

        listener = _DummyListener(hotkey="ctrl+space")
        self.main._hotkey_listener = listener
        tray = Mock()
        get_state().set_tray(tray)

        with self.assertLogs(self.main.log, level="INFO") as logs:
            self.main.on_hotkey_change("ctrl+f9")

        self.assertEqual(listener.hotkey, "ctrl+f9")
        self.assertEqual(config_manager.get().hotkey, "ctrl+f9")
        with open(self.config_file, "r", encoding="utf-8") as f:
            self.assertEqual(json.load(f)["hotkey"], "ctrl+f9")
        tray.notify.assert_not_called()
        self.assertIn("快捷键已更新为: CTRL+F9", "\n".join(logs.output))

    def test_on_hotkey_change_rollback_save_failure_notifies_and_logs(self):
        # 模拟设置子进程已写入新键后目录变为不可写，且监听器注册新键失败需回滚配置
        config_manager._config_path = lambda: self.unwritable_file
        config_manager._config_cache = config_manager.AppConfig(hotkey="ctrl+f9")

        listener = _DummyListener(hotkey="ctrl+space", fail_on={"ctrl+f9"})
        self.main._hotkey_listener = listener
        tray = Mock()
        get_state().set_tray(tray)

        with self.assertLogs(self.main.log, level="ERROR") as logs:
            self.main.on_hotkey_change("ctrl+f9")

        self.assertEqual(listener.hotkey, "ctrl+space")
        tray.notify.assert_called_once_with(
            i18n.t("notifications.hotkey_failed"), i18n.t("settings.save_failed"), force=True
        )
        joined = "\n".join(logs.output)
        self.assertIn("更新快捷键失败", joined)
        self.assertIn("回滚快捷键配置失败", joined)

    def test_on_hotkey_change_rollback_save_success_restores_disk(self):
        # 目录可写时监听失败应把磁盘配置回滚为旧键并按原通知告知用户
        cfg = config_manager.AppConfig(hotkey="ctrl+f9")
        self.assertTrue(config_manager.save(cfg))

        listener = _DummyListener(hotkey="ctrl+space", fail_on={"ctrl+f9"})
        self.main._hotkey_listener = listener
        tray = Mock()
        get_state().set_tray(tray)

        with self.assertLogs(self.main.log, level="ERROR"):
            self.main.on_hotkey_change("ctrl+f9")

        self.assertEqual(config_manager.get().hotkey, "ctrl+space")
        with open(self.config_file, "r", encoding="utf-8") as f:
            self.assertEqual(json.load(f)["hotkey"], "ctrl+space")
        tray.notify.assert_called_once_with(
            i18n.t("notifications.hotkey_failed"), "CTRL+F9", force=True
        )

    def test_language_switch_save_failure_notifies_logs_and_keeps_language(self):
        config_manager._config_path = lambda: self.unwritable_file
        config_manager._config_cache = config_manager.AppConfig(language="zh_CN")

        tray, icon = _make_tray()
        self.trays.append(tray)
        notified = threading.Event()
        notify_calls = []

        def record_notify(title, msg, force=False):
            notify_calls.append((title, msg, force))
            notified.set()

        tray.notify = record_notify
        cb = tray._create_language_callback("en")

        with self.assertLogs("ui.tray_app", level="ERROR") as logs:
            cb(icon, None)
            self.assertTrue(notified.wait(timeout=3.0))

        self.assertEqual(i18n.get_language(), "zh_CN")
        self.assertEqual(config_manager.get().language, "zh_CN")
        self.assertEqual(
            notify_calls, [(i18n.t("language.current"), i18n.t("settings.save_failed"), True)]
        )
        self.assertIn("语言配置保存失败", "\n".join(logs.output))

    def test_language_switch_save_success_persists_and_switches(self):
        cfg = config_manager.AppConfig(language="zh_CN")
        self.assertTrue(config_manager.save(cfg))

        tray, icon = _make_tray()
        self.trays.append(tray)
        done = threading.Event()
        tray.notify = Mock()

        def on_menu_update():
            if i18n.get_language() == "en":
                done.set()

        icon.update_menu.side_effect = on_menu_update

        cb = tray._create_language_callback("en")
        cb(icon, None)
        self.assertTrue(done.wait(timeout=3.0))

        self.assertEqual(i18n.get_language(), "en")
        self.assertEqual(config_manager.get().language, "en")
        with open(self.config_file, "r", encoding="utf-8") as f:
            self.assertEqual(json.load(f)["language"], "en")
        tray.notify.assert_not_called()

    def test_notify_strings_fit_win32_balloon_limits(self):
        # Windows NOTIFYICONDATAW: szInfoTitle<=64 WCHAR, szInfo<=256 WCHAR
        for lang in ("zh_CN", "en"):
            i18n.init(lang)
            for title_key in (
                "settings.hotkey_section",
                "notifications.hotkey_failed",
                "language.current",
            ):
                title = i18n.t(title_key)
                self.assertNotEqual(title, title_key)
                self.assertLess(len(title), 64, f"{lang}:{title_key}")
            msg = i18n.t("settings.save_failed")
            self.assertNotEqual(msg, "settings.save_failed")
            self.assertLess(len(msg), 256, f"{lang}:settings.save_failed")


if __name__ == "__main__":
    unittest.main()
