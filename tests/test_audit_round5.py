"""第五轮审计回归测试：对话框 IPC、配置原子写入、BOM 与符号链接。"""

import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import config_manager


class TestDialogIpcWhenStdoutMissing(unittest.TestCase):
    """打包 --noconsole 时 sys.stdout 为 None，对话框结果仍必须回到父进程。"""

    def test_emit_dialog_result_reaches_pipe_when_stdout_is_none(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        code = r"""
import sys
sys.stdout = None
sys.stderr = None
from ui.dialog_runner import ensure_stdio_for_ipc, emit_dialog_result
ensure_stdio_for_ipc()
emit_dialog_result({"hotkey": "ctrl+f9"})
"""
        result = subprocess.run(
            [sys.executable, "-c", code],
            cwd=root,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(payload, {"hotkey": "ctrl+f9"})

    def test_print_alone_is_dropped_when_stdout_is_none(self):
        result = subprocess.run(
            [sys.executable, "-c", "import sys; sys.stdout = None; print('{\"hotkey\": null}')"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=10,
        )
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")


class TestConfigAtomicWriteAndRecovery(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.config_file = os.path.join(self.temp_dir, "config.json")
        self.original_path = config_manager._config_path
        config_manager._config_path = lambda: self.config_file
        config_manager._config_cache = None

    def tearDown(self):
        config_manager._config_path = self.original_path
        config_manager._config_cache = None
        for name in os.listdir(self.temp_dir):
            path = os.path.join(self.temp_dir, name)
            if os.path.islink(path) or os.path.isfile(path):
                os.remove(path)
        os.rmdir(self.temp_dir)

    def test_concurrent_saves_do_not_fail_on_shared_temp_name(self):
        config_manager.save(config_manager.AppConfig())
        errors = []
        results = []

        def worker(hotkey):
            try:
                cfg = config_manager.AppConfig(hotkey=hotkey)
                for _ in range(20):
                    results.append(config_manager.save(cfg))
            except Exception as exc:
                errors.append(exc)

        threads = [
            threading.Thread(target=worker, args=("ctrl+f9",)),
            threading.Thread(target=worker, args=("ctrl+f12",)),
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        self.assertEqual(errors, [])
        self.assertTrue(results)
        self.assertTrue(all(results), results)
        with open(self.config_file, "r", encoding="utf-8") as f:
            data = json.load(f)
        self.assertIn(data["hotkey"], {"ctrl+f9", "ctrl+f12"})
        leftovers = [
            name for name in os.listdir(self.temp_dir)
            if name.endswith(".tmp") or name == "config.json.tmp"
        ]
        self.assertEqual(leftovers, [])

    def test_cross_process_saves_do_not_fail_on_shared_temp_name(self):
        config_manager.save(config_manager.AppConfig())
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        script = f"""
import sys
sys.path.insert(0, {root!r})
from config import config_manager
config_manager._config_path = lambda: {self.config_file!r}
config_manager._config_cache = None
config_manager.load()
fails = 0
for i in range(30):
    cfg = config_manager.AppConfig(hotkey="ctrl+f9" if i % 2 == 0 else "ctrl+f12")
    if not config_manager.save(cfg):
        fails += 1
print(fails)
"""
        workers = [
            subprocess.Popen(
                [sys.executable, "-c", script],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            for _ in range(2)
        ]
        outputs = [worker.communicate(timeout=15) for worker in workers]
        for worker, (stdout, stderr) in zip(workers, outputs):
            self.assertEqual(worker.returncode, 0, stderr)
            self.assertEqual(stdout.strip(), "0", stderr)
        with open(self.config_file, "r", encoding="utf-8") as f:
            json.load(f)

    def test_load_accepts_utf8_bom(self):
        payload = {
            "hotkey": "ctrl+f9",
            "autostart": False,
            "notify_on_topmost": False,
            "language": "en",
        }
        with open(self.config_file, "wb") as f:
            f.write(b"\xef\xbb\xbf" + json.dumps(payload).encode("utf-8"))

        cfg = config_manager.load()
        self.assertEqual(cfg.hotkey, "ctrl+f9")
        self.assertEqual(cfg.language, "en")
        self.assertFalse(cfg.notify_on_topmost)

        self.assertTrue(config_manager.update(notify_on_topmost=True))
        self.assertEqual(config_manager.get().hotkey, "ctrl+f9")
        self.assertEqual(config_manager.get().language, "en")

    @unittest.skipIf(sys.platform == "win32", "POSIX symlink semantics")
    def test_save_preserves_symlink_and_updates_target(self):
        real_path = os.path.join(self.temp_dir, "real-config.json")
        with open(real_path, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "hotkey": "ctrl+space",
                    "autostart": False,
                    "notify_on_topmost": True,
                    "language": "zh_CN",
                },
                f,
            )
        os.symlink(real_path, self.config_file)

        cfg = config_manager.load()
        self.assertEqual(cfg.hotkey, "ctrl+space")
        cfg.hotkey = "ctrl+f9"
        self.assertTrue(config_manager.save(cfg))

        self.assertTrue(os.path.islink(self.config_file))
        with open(real_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(data["hotkey"], "ctrl+f9")
        self.assertEqual(config_manager.load().hotkey, "ctrl+f9")

    def _permission_error(self, winerror):
        err = PermissionError(13, "Access is denied")
        err.winerror = winerror
        err.errno = 13
        return err

    def test_transient_replace_permission_error_retries_and_succeeds(self):
        config_manager.save(config_manager.AppConfig(hotkey="ctrl+space"))
        calls = {"n": 0}
        real_replace = os.replace

        def flaky_replace(src, dst):
            calls["n"] += 1
            if calls["n"] < 3:
                raise self._permission_error(5 if calls["n"] == 1 else 32)
            return real_replace(src, dst)

        with patch("config.config_manager.os.replace", side_effect=flaky_replace), \
             patch("config.config_manager.time.sleep"):
            self.assertTrue(config_manager.save(config_manager.AppConfig(hotkey="ctrl+f9")))

        self.assertGreaterEqual(calls["n"], 3)
        with open(self.config_file, "r", encoding="utf-8") as f:
            self.assertEqual(json.load(f)["hotkey"], "ctrl+f9")
        leftovers = [name for name in os.listdir(self.temp_dir) if name.endswith(".tmp")]
        self.assertEqual(leftovers, [])

    def test_persistent_replace_permission_error_exhausts_and_cleans_temp(self):
        config_manager.save(config_manager.AppConfig(hotkey="ctrl+space"))

        def always_denied(src, dst):
            raise self._permission_error(5)

        with patch("config.config_manager.os.replace", side_effect=always_denied), \
             patch("config.config_manager.time.sleep"):
            self.assertFalse(config_manager.save(config_manager.AppConfig(hotkey="ctrl+f9")))

        with open(self.config_file, "r", encoding="utf-8") as f:
            self.assertEqual(json.load(f)["hotkey"], "ctrl+space")
        leftovers = [name for name in os.listdir(self.temp_dir) if name.endswith(".tmp")]
        self.assertEqual(leftovers, [])

    def test_transient_read_permission_error_retries_and_loads(self):
        payload = {
            "hotkey": "ctrl+f12",
            "autostart": False,
            "notify_on_topmost": True,
            "language": "zh_CN",
        }
        with open(self.config_file, "w", encoding="utf-8") as f:
            json.dump(payload, f)

        calls = {"n": 0}
        real_open = open

        def flaky_open(path, *args, **kwargs):
            if os.path.abspath(path) == os.path.abspath(self.config_file):
                calls["n"] += 1
                if calls["n"] < 3:
                    raise self._permission_error(32)
            return real_open(path, *args, **kwargs)

        with patch("builtins.open", side_effect=flaky_open), \
             patch("config.config_manager.time.sleep"):
            data = config_manager._read_json_file(self.config_file)

        self.assertGreaterEqual(calls["n"], 3)
        self.assertEqual(data["hotkey"], "ctrl+f12")
        cfg = config_manager.load()
        self.assertEqual(cfg.hotkey, "ctrl+f12")


class TestTrayDialogSpawnUsesDevNullStdin(unittest.TestCase):
    def test_settings_and_hotkey_subprocess_pass_devnull_stdin(self):
        from ui.tray_app import TrayApp

        captured = []

        def fake_run(cmd, **kwargs):
            captured.append(kwargs)
            return subprocess.CompletedProcess(
                cmd, 0, stdout=json.dumps({"hotkey": None, "saved": False}) + "\n", stderr=""
            )

        fake_icon = Mock()
        fake_icon.HAS_NOTIFICATION = True
        from core.i18n import init as init_i18n
        init_i18n("zh_CN")
        with patch("ui.tray_app.pystray.Icon", return_value=fake_icon):
            tray = TrayApp()
        try:
            with patch("ui.tray_app.subprocess.run", side_effect=fake_run):
                tray._show_settings(fake_icon, None)
                tray._dialog_lock.acquire(timeout=3.0)
                tray._dialog_lock.release()
                tray._show_hotkey_settings(fake_icon, None)
                tray._dialog_lock.acquire(timeout=3.0)
                tray._dialog_lock.release()
        finally:
            if tray._on_config_changed in config_manager._change_callbacks:
                config_manager._change_callbacks.remove(tray._on_config_changed)
            from core import i18n
            if tray._on_language_changed in i18n._change_callbacks:
                i18n._change_callbacks.remove(tray._on_language_changed)

        self.assertEqual(len(captured), 2)
        for kwargs in captured:
            self.assertIs(kwargs.get("stdin"), subprocess.DEVNULL)
            self.assertTrue(kwargs.get("capture_output"))


if __name__ == "__main__":
    unittest.main()
