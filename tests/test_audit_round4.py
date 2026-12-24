"""第四轮审计回归测试：托盘线程安全、Wayland 启动提示、导入失败与第二实例。"""

import os
import subprocess
import sys
import threading
import time
import types
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import config_manager
from core import i18n
from core.app_state import reset_state


def _make_tray():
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


class TestTrayUiSerialization(unittest.TestCase):
    def setUp(self):
        i18n.init("zh_CN")
        reset_state()
        self.trays = []

    def tearDown(self):
        for tray in self.trays:
            _cleanup_tray(tray)
        reset_state()

    def _tray(self):
        tray, icon = _make_tray()
        self.trays.append(tray)
        return tray, icon

    def test_concurrent_icon_menu_and_notify_do_not_overlap(self):
        from ui.tray_app import TrayApp

        original_get = config_manager.get
        cfg = config_manager.AppConfig(notify_on_topmost=True)
        config_manager.get = lambda: cfg
        self.addCleanup(lambda: setattr(config_manager, "get", original_get))
        active = {"n": 0, "max": 0}
        guard = threading.Lock()
        counts = {"menu": 0, "icon": 0, "notify": 0}

        def mark(kind):
            with guard:
                active["n"] += 1
                active["max"] = max(active["max"], active["n"])
                counts[kind] += 1
            time.sleep(0.01)
            with guard:
                active["n"] -= 1

        class FakeIcon:
            HAS_NOTIFICATION = True

            def __init__(self):
                self._icon = None

            @property
            def icon(self):
                return self._icon

            @icon.setter
            def icon(self, value):
                mark("icon")
                self._icon = value

            def update_menu(self):
                mark("menu")

            def notify(self, *args, **kwargs):
                mark("notify")

            def stop(self):
                pass

            def run(self):
                pass

        fake_icon = FakeIcon()
        with patch("ui.tray_app.pystray.Icon", return_value=fake_icon):
            tray = TrayApp()
        self.trays.append(tray)

        errors = []

        def worker(kind):
            try:
                if kind == "menu":
                    tray.update_menu()
                elif kind == "icon":
                    tray.update_icon(True)
                else:
                    tray.notify("标题", "消息", force=True)
            except Exception as exc:
                errors.append(exc)

        threads = [
            threading.Thread(target=worker, args=(kind,))
            for kind in ("menu", "icon", "notify") * 6
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=3.0)
            self.assertFalse(thread.is_alive())

        self.assertEqual(errors, [])
        self.assertEqual(active["max"], 1, "tray UI mutations overlapped across threads")
        self.assertEqual(counts["menu"], 6)
        self.assertEqual(counts["icon"], 6)
        self.assertEqual(counts["notify"], 6)

    def test_update_menu_can_reenter_update_icon_without_deadlock(self):
        tray, icon = self._tray()
        finished = threading.Event()

        def nested_update():
            tray.update_icon(True)
            finished.set()

        icon.update_menu.side_effect = nested_update
        worker = threading.Thread(target=tray.update_menu)
        worker.start()
        worker.join(timeout=2.0)
        self.assertFalse(worker.is_alive(), "re-entrant tray UI update deadlocked")
        self.assertTrue(finished.is_set())

    def test_stop_does_not_need_tray_ui_lock(self):
        tray, icon = self._tray()
        held = threading.Event()
        release = threading.Event()

        def hold_lock():
            with tray._tray_ui_lock:
                held.set()
                release.wait(timeout=2.0)

        holder = threading.Thread(target=hold_lock)
        holder.start()
        self.assertTrue(held.wait(timeout=1.0))
        tray.stop()
        icon.stop.assert_called_once()
        release.set()
        holder.join(timeout=1.0)

    def test_macos_offthread_update_is_dispatched_with_callAfter(self):
        tray, icon = self._tray()
        tray._tray_loop_running = True
        tray._ui_thread_id = threading.get_ident()
        scheduled = []

        def fake_call_after(fn):
            scheduled.append(fn)

        helper = types.ModuleType("PyObjCTools.AppHelper")
        helper.callAfter = fake_call_after
        pyobjc = types.ModuleType("PyObjCTools")
        pyobjc.AppHelper = helper

        done = threading.Event()

        def worker():
            tray.update_icon(True)
            done.set()

        with patch.object(sys, "platform", "darwin"), \
             patch.dict(sys.modules, {"PyObjCTools": pyobjc, "PyObjCTools.AppHelper": helper}):
            thread = threading.Thread(target=worker)
            thread.start()
            self.assertTrue(done.wait(timeout=1.0))
            thread.join(timeout=1.0)
            self.assertEqual(len(scheduled), 1)
            self.assertFalse(icon.icon is tray.icon_active)
            scheduled[0]()

        self.assertIs(icon.icon, tray.icon_active)


class TestLinuxDisplayStartupMessages(unittest.TestCase):
    def _run_main(self, extra_env):
        env = os.environ.copy()
        env.update(extra_env)
        return subprocess.run(
            [sys.executable, os.path.join(os.path.dirname(__file__), "..", "main.py")],
            cwd=os.path.join(os.path.dirname(__file__), ".."),
            env=env,
            capture_output=True,
            text=True,
            timeout=10,
        )

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux display checks")
    def test_pure_wayland_startup_explains_x11_xwayland_requirement(self):
        result = self._run_main({"DISPLAY": "", "WAYLAND_DISPLAY": "wayland-0"})
        combined = f"{result.stdout}\n{result.stderr}"
        self.assertEqual(result.returncode, 1)
        self.assertNotIn("NameError", combined)
        self.assertNotIn("Traceback", combined)
        self.assertTrue(
            "XWayland" in combined or "X11" in combined,
            combined,
        )
        self.assertIn("Wayland", combined)

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux display checks")
    def test_missing_display_startup_is_readable_without_traceback(self):
        result = self._run_main({"DISPLAY": "", "WAYLAND_DISPLAY": ""})
        combined = f"{result.stdout}\n{result.stderr}"
        self.assertEqual(result.returncode, 1)
        self.assertNotIn("NameError", combined)
        self.assertNotIn("Traceback", combined)
        self.assertIn("DISPLAY", combined)

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux display checks")
    def test_xwayland_display_is_accepted_by_startup_check(self):
        import main

        with patch.dict(os.environ, {"DISPLAY": ":0", "WAYLAND_DISPLAY": "wayland-0"}):
            self.assertIsNone(main._linux_missing_x11_message())
            self.assertTrue(main._display_available())

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux display checks")
    def test_wayland_without_display_is_not_treated_as_gui_capable(self):
        import main

        with patch.dict(os.environ, {"DISPLAY": "", "WAYLAND_DISPLAY": "wayland-0"}):
            self.assertFalse(main._display_available())
            message = main._linux_missing_x11_message()
        self.assertIsNotNone(message)
        self.assertIn("XWayland", message)

    def test_startup_failure_before_runtime_globals_does_not_raise_nameerror(self):
        import main

        with patch.object(main, "_hotkey_listener", None), \
             patch.object(main, "_window_manager", None), \
             patch.object(main, "_display_available", return_value=False), \
             patch.object(main.sys, "exit", side_effect=SystemExit(1)), \
             patch("builtins.print"):
            with self.assertRaises(SystemExit):
                main._startup_failure(RuntimeError("Bad display name \"\""))


class TestSecondInstanceNotice(unittest.TestCase):
    def test_already_running_prints_message_and_skips_dialog_without_display(self):
        import main

        with patch.object(main, "_display_available", return_value=False), \
             patch("tkinter.Tk") as mock_tk, \
             patch("builtins.print") as mock_print:
            main._notify_already_running()
        mock_tk.assert_not_called()
        printed = " ".join(str(call.args[0]) for call in mock_print.call_args_list)
        self.assertTrue(
            "已在运行" in printed or "already running" in printed,
            printed,
        )

    def test_already_running_shows_dialog_when_display_available(self):
        import main

        i18n.init("en")
        fake_root = Mock()
        with patch.object(main, "_display_available", return_value=True), \
             patch("tkinter.Tk", return_value=fake_root), \
             patch("tkinter.messagebox.showinfo") as mock_box, \
             patch("builtins.print"):
            main._notify_already_running()
        mock_box.assert_called_once()
        fake_root.destroy.assert_called()
        i18n.init("zh_CN")

    def test_main_second_instance_notifies_and_does_not_start_tray(self):
        import main

        with patch.object(main.sys, "argv", ["main.py"]), \
             patch("core.single_instance.acquire", return_value=False), \
             patch.object(main, "_notify_already_running") as notify, \
             patch.object(main, "TrayApp") as tray_cls:
            main.main()
        notify.assert_called_once()
        tray_cls.assert_not_called()


if __name__ == "__main__":
    unittest.main()
