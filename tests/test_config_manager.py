"""
test_config_manager.py  —  配置管理模块测试
"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import config_manager


class TestAppConfig(unittest.TestCase):
    """AppConfig 数据类测试"""
    
    def test_default_values(self):
        """测试默认值"""
        config = config_manager.AppConfig()
        self.assertEqual(config.hotkey, "ctrl+space")
        self.assertFalse(config.autostart)
        self.assertTrue(config.notify_on_topmost)
        self.assertFalse(hasattr(config, "show_title_prefix"))
    
    def test_hotkey_normalization(self):
        """测试快捷键规范化"""
        config = config_manager.AppConfig(hotkey="  CTRL+SPACE  ")
        self.assertEqual(config.hotkey, "ctrl+space")
    
    def test_is_valid_hotkey(self):
        """测试快捷键验证"""
        config = config_manager.AppConfig(hotkey="ctrl+space")
        self.assertTrue(config.is_valid_hotkey())
        
        config2 = config_manager.AppConfig(hotkey="ctrl+f9")
        self.assertTrue(config2.is_valid_hotkey())
    
    def test_invalid_hotkey_gets_reset(self):
        """测试无效快捷键被重置"""
        config = config_manager.AppConfig(hotkey="invalid")
        self.assertEqual(config.hotkey, "ctrl+space")
    
    def test_to_dict(self):
        """测试转换为字典"""
        config = config_manager.AppConfig(hotkey="ctrl+f9")
        data = config.to_dict()
        self.assertEqual(data["hotkey"], "ctrl+f9")
        self.assertIn("version", data)
    
    def test_from_dict(self):
        """测试从字典创建"""
        data = {"hotkey": "ctrl+f12", "autostart": True}
        config = config_manager.AppConfig.from_dict(data)
        self.assertEqual(config.hotkey, "ctrl+f12")
        self.assertTrue(config.autostart)
    
    def test_from_dict_ignores_unknown_keys(self):
        """测试从字典创建时忽略未知字段"""
        data = {"hotkey": "ctrl+f12", "unknown_field": "value"}
        config = config_manager.AppConfig.from_dict(data)
        self.assertEqual(config.hotkey, "ctrl+f12")
        self.assertFalse(hasattr(config, "unknown_field"))

    def test_from_dict_ignores_removed_show_title_prefix(self):
        """旧 config.json 残留已下线的 show_title_prefix 时加载不报错、不保留"""
        config = config_manager.AppConfig.from_dict({"show_title_prefix": True})
        self.assertFalse(hasattr(config, "show_title_prefix"))
        self.assertNotIn("show_title_prefix", config.to_dict())


class TestConfigManager(unittest.TestCase):
    """配置管理器测试"""
    
    def setUp(self):
        """测试前准备"""
        config_manager._config_cache = None
    
    def test_load_default(self):
        """测试加载默认配置"""
        config = config_manager.load()
        self.assertIsInstance(config, config_manager.AppConfig)
    
    def test_get_returns_cached(self):
        """测试 get 返回缓存实例"""
        config1 = config_manager.get()
        config2 = config_manager.get()
        self.assertIs(config1, config2)
    
    def test_update_changes_config(self):
        """测试更新配置"""
        config_manager._config_cache = config_manager.AppConfig()
        
        config_manager.update(notify_on_topmost=False)
        config = config_manager.get()
        self.assertFalse(config.notify_on_topmost)
        
        config_manager.update(notify_on_topmost=True)


class TestConfigPersistence(unittest.TestCase):
    """配置持久化测试"""
    
    def setUp(self):
        """创建临时目录"""
        self.temp_dir = tempfile.mkdtemp()
        self.config_file = os.path.join(self.temp_dir, "config.json")
        
        self.original_path = config_manager._config_path
        config_manager._config_path = lambda: self.config_file
        config_manager._config_cache = None
    
    def tearDown(self):
        """清理临时目录"""
        config_manager._config_path = self.original_path
        config_manager._config_cache = None
        
        if os.path.exists(self.config_file):
            os.remove(self.config_file)
        os.rmdir(self.temp_dir)
    
    def test_save_and_load(self):
        """测试保存和加载"""
        config = config_manager.AppConfig(hotkey="ctrl+f9", autostart=True)
        config_manager.save(config)
        
        self.assertTrue(os.path.exists(self.config_file))
        
        with open(self.config_file, 'r', encoding='utf-8') as f:
            data = json.load(f)
        
        self.assertEqual(data["hotkey"], "ctrl+f9")
        self.assertTrue(data["autostart"])



class TestReservedHotkeyAliases(unittest.TestCase):
    """保留组合换别名拼写（super/cmd/win、escape/esc）也必须拒绝。"""

    def test_alias_spellings_of_reserved_rejected(self):
        v = config_manager.validate_hotkey
        for hotkey in ("alt+escape", "super+l", "cmd+l", "super+d",
                       "super+tab", "super+q", "win+q",
                       "ctrl+shift+escape", "win+super+l"):
            self.assertFalse(v(hotkey), hotkey)

    def test_non_reserved_alias_spellings_allowed(self):
        v = config_manager.validate_hotkey
        for hotkey in ("win+t", "super+t", "cmd+t", "ctrl+escape", "ctrl+space"):
            self.assertTrue(v(hotkey), hotkey)

    def test_reserved_alias_config_resets_to_default(self):
        self.assertEqual(
            config_manager.AppConfig(hotkey="super+l").hotkey, "ctrl+space")


class TestSaveFailureReporting(unittest.TestCase):
    """配置落盘失败不能报成功：save/update 返回 False、内存回滚、不通知。"""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.blocker = os.path.join(self.temp_dir, "blocker")
        with open(self.blocker, "w") as f:
            f.write("x")
        # blocker 是文件，其下建目录必失败，模拟配置路径不可写
        self.bad_file = os.path.join(self.blocker, "sub", "config.json")
        self.original_path = config_manager._config_path
        config_manager._config_path = lambda: self.bad_file
        config_manager._config_cache = config_manager.AppConfig()

    def tearDown(self):
        config_manager._config_path = self.original_path
        config_manager._config_cache = None
        os.remove(self.blocker)
        os.rmdir(self.temp_dir)

    def test_save_returns_false_when_unwritable(self):
        self.assertFalse(config_manager.save(config_manager.get()))
        self.assertFalse(os.path.exists(self.bad_file))

    def test_update_returns_false_and_rolls_back(self):
        notified = []
        config_manager.on_change(notified.append)
        try:
            ok = config_manager.update(notify_on_topmost=False)
        finally:
            config_manager._change_callbacks.remove(notified.append)
        self.assertFalse(ok)
        self.assertTrue(config_manager.get().notify_on_topmost)
        self.assertEqual(notified, [])

    def test_update_no_change_is_success(self):
        self.assertTrue(config_manager.update(notify_on_topmost=True))

    def test_update_rejected_value_is_failure(self):
        self.assertFalse(config_manager.update(notify_on_topmost="yes"))
        self.assertTrue(config_manager.get().notify_on_topmost)


class TestSettingsWindowHotkeyPersistence(unittest.TestCase):
    """设置窗口修改快捷键必须真正落盘，且对话框复用父窗不产生跨解释器空白标签。"""

    @classmethod
    def setUpClass(cls):
        try:
            import tkinter as tk
            cls._root = tk.Tk()
            cls._root.withdraw()
        except Exception as e:
            cls._root = None
            cls._tk_skip_reason = f"tkinter display unavailable: {e}"

    @classmethod
    def tearDownClass(cls):
        if cls._root is not None:
            try:
                cls._root.destroy()
            except Exception:
                pass
            cls._root = None

    def setUp(self):
        if self._root is None:
            self.skipTest(self._tk_skip_reason)
        self.temp_dir = tempfile.mkdtemp()
        self.config_file = os.path.join(self.temp_dir, "config.json")
        self.original_path = config_manager._config_path
        config_manager._config_path = lambda: self.config_file
        config_manager._config_cache = None

    def tearDown(self):
        config_manager._config_path = self.original_path
        config_manager._config_cache = None
        for name in os.listdir(self.temp_dir):
            os.remove(os.path.join(self.temp_dir, name))
        os.rmdir(self.temp_dir)

    def _make_window(self):
        import tkinter as tk
        win = tk.Toplevel(self._root)
        win.withdraw()
        return win

    @staticmethod
    def _find_widgets(root, widget_class):
        found = []
        for child in root.winfo_children():
            if child.winfo_class() == widget_class:
                found.append(child)
            found.extend(TestSettingsWindowHotkeyPersistence._find_widgets(child, widget_class))
        return found

    def test_change_hotkey_in_subprocess_mode_persists_to_disk(self):
        from unittest.mock import patch
        from core.i18n import init as init_i18n, t
        from ui import settings_window

        init_i18n("zh_CN")
        cfg = config_manager.load()
        self.assertTrue(config_manager.save(cfg))

        win = self._make_window()
        try:
            settings_window._create_widgets(win, None, cfg)
            change_btn = [
                b for b in self._find_widgets(win, "TButton")
                if b.cget("text") == t("settings.change")
            ][0]
            with patch("ui.hotkey_dialog.show_hotkey_dialog", return_value="ctrl+f9") as mock_dlg:
                change_btn.invoke()
            mock_dlg.assert_called_once_with("ctrl+space", parent=win)
            labels_text = "\n".join(
                str(lbl.cget("text")) for lbl in self._find_widgets(win, "TLabel")
            )
            self.assertIn("CTRL+F9", labels_text)
        finally:
            win.destroy()

        with open(self.config_file, "r", encoding="utf-8") as f:
            disk = json.load(f)
        self.assertEqual(disk["hotkey"], "ctrl+f9")
        self.assertEqual(config_manager.load().hotkey, "ctrl+f9")

    def test_change_hotkey_in_tray_mode_persists_to_disk(self):
        from unittest.mock import Mock, patch
        from core.i18n import init as init_i18n, t
        from ui import settings_window

        init_i18n("zh_CN")
        cfg = config_manager.load()
        self.assertTrue(config_manager.save(cfg))

        tray = Mock()
        tray.on_hotkey_change.side_effect = lambda hk: config_manager.update(hotkey=hk)

        win = self._make_window()
        try:
            settings_window._create_widgets(win, tray, cfg)
            change_btn = [
                b for b in self._find_widgets(win, "TButton")
                if b.cget("text") == t("settings.change")
            ][0]
            with patch("ui.hotkey_dialog.show_hotkey_dialog", return_value="ctrl+f12"):
                change_btn.invoke()
            tray.on_hotkey_change.assert_called_once_with("ctrl+f12")
        finally:
            win.destroy()

        with open(self.config_file, "r", encoding="utf-8") as f:
            disk = json.load(f)
        self.assertEqual(disk["hotkey"], "ctrl+f12")

    def test_change_hotkey_unwritable_rolls_back_and_reports_error(self):
        from unittest.mock import patch
        from core.i18n import init as init_i18n, t
        from ui import settings_window

        init_i18n("zh_CN")
        blocker = os.path.join(self.temp_dir, "blocker")
        with open(blocker, "w", encoding="utf-8") as f:
            f.write("x")
        bad_file = os.path.join(blocker, "sub", "config.json")
        config_manager._config_path = lambda: bad_file
        cfg = config_manager.AppConfig(hotkey="ctrl+space")
        config_manager._config_cache = cfg

        win = self._make_window()
        try:
            settings_window._create_widgets(win, None, cfg)
            change_btn = [
                b for b in self._find_widgets(win, "TButton")
                if b.cget("text") == t("settings.change")
            ][0]
            with patch("ui.hotkey_dialog.show_hotkey_dialog", return_value="ctrl+f9"), \
                 patch("ui.settings_window.messagebox.showerror") as mock_err:
                change_btn.invoke()
            mock_err.assert_called_once()
            self.assertEqual(cfg.hotkey, "ctrl+space")
            self.assertEqual(config_manager.get().hotkey, "ctrl+space")
            labels_text = "\n".join(
                str(lbl.cget("text")) for lbl in self._find_widgets(win, "TLabel")
            )
            self.assertIn("CTRL+SPACE", labels_text)
            self.assertNotIn("CTRL+F9", labels_text)
        finally:
            win.destroy()

    def test_hotkey_dialog_with_parent_displays_and_updates_hotkey(self):
        import tkinter as tk
        from core.i18n import init as init_i18n, t
        from ui import hotkey_dialog

        init_i18n("zh_CN")
        observed = {}
        orig_wait = tk.Toplevel.wait_window

        def fake_wait(dlg):
            tv_labels = [
                lbl for lbl in self._find_widgets(dlg, "TLabel")
                if str(lbl.cget("textvariable"))
            ]
            self.assertEqual(len(tv_labels), 1)
            tv = str(tv_labels[0].cget("textvariable"))
            observed["initial"] = dlg.getvar(tv)
            preset_btn = [
                b for b in self._find_widgets(dlg, "TButton")
                if b.cget("text") == "CTRL+F9"
            ][0]
            preset_btn.invoke()
            observed["after_preset"] = dlg.getvar(tv)
            ok_btn = [
                b for b in self._find_widgets(dlg, "TButton")
                if b.cget("text") == t("hotkey_dialog.ok")
            ][0]
            ok_btn.invoke()

        tk.Toplevel.wait_window = fake_wait
        try:
            res = hotkey_dialog.show_hotkey_dialog("ctrl+space", parent=self._root)
        finally:
            tk.Toplevel.wait_window = orig_wait

        self.assertEqual(res, "ctrl+f9")
        self.assertEqual(observed["initial"], "CTRL+SPACE")
        self.assertEqual(observed["after_preset"], "CTRL+F9")


class TestConfigVersionRefresh(unittest.TestCase):
    """旧配置里的 version 字段读入后必须刷新为当前版本，保存时写出当前版本。"""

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
            os.remove(os.path.join(self.temp_dir, name))
        os.rmdir(self.temp_dir)

    def test_from_dict_discards_old_version(self):
        current_version = config_manager.AppConfig.version
        cfg = config_manager.AppConfig.from_dict({
            "hotkey": "ctrl+f9",
            "autostart": True,
            "notify_on_topmost": False,
            "language": "en",
            "version": "1.1.0",
        })
        self.assertEqual(cfg.version, current_version)
        self.assertNotEqual(cfg.version, "1.1.0")
        self.assertEqual(cfg.hotkey, "ctrl+f9")
        self.assertTrue(cfg.autostart)
        self.assertFalse(cfg.notify_on_topmost)
        self.assertEqual(cfg.language, "en")
        self.assertEqual(cfg.to_dict()["version"], current_version)

    def test_load_and_save_refreshes_old_config_file_version(self):
        current_version = config_manager.AppConfig.version
        with open(self.config_file, "w", encoding="utf-8") as f:
            json.dump({
                "hotkey": "ctrl+f12",
                "autostart": True,
                "notify_on_topmost": False,
                "language": "en",
                "version": "1.2.0",
            }, f)

        cfg = config_manager.load()
        self.assertEqual(cfg.version, current_version)
        self.assertEqual(cfg.hotkey, "ctrl+f12")
        self.assertTrue(cfg.autostart)
        self.assertFalse(cfg.notify_on_topmost)
        self.assertEqual(cfg.language, "en")

        self.assertTrue(config_manager.save(cfg))
        with open(self.config_file, "r", encoding="utf-8") as f:
            disk = json.load(f)
        self.assertEqual(disk["version"], current_version)

    def test_to_dict_always_writes_current_version(self):
        current_version = config_manager.AppConfig.version
        cfg = config_manager.AppConfig(version="1.0.0")
        self.assertEqual(cfg.to_dict()["version"], current_version)


class TestCrossProcessConfigUpdate(unittest.TestCase):
    """跨进程配置更新前重读磁盘合并，避免陈旧快照覆盖另一进程已写入字段。"""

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
            os.remove(os.path.join(self.temp_dir, name))
        os.rmdir(self.temp_dir)

    def _write_disk(self, data: dict) -> None:
        with open(self.config_file, "w", encoding="utf-8") as f:
            json.dump(data, f)

    def _read_disk(self) -> dict:
        with open(self.config_file, "r", encoding="utf-8") as f:
            return json.load(f)

    def test_update_preserves_other_process_disk_changes(self):
        self._write_disk({
            "hotkey": "ctrl+space",
            "autostart": False,
            "notify_on_topmost": True,
            "language": "zh_CN",
        })
        cfg = config_manager.load()
        self.assertEqual(cfg.language, "zh_CN")
        self.assertFalse(cfg.autostart)

        # 模拟主进程在托盘中修改了 language 与 autostart 并落盘
        self._write_disk({
            "hotkey": "ctrl+space",
            "autostart": True,
            "notify_on_topmost": True,
            "language": "en",
        })

        self.assertTrue(config_manager.update(notify_on_topmost=False))

        disk = self._read_disk()
        self.assertEqual(disk["language"], "en")
        self.assertTrue(disk["autostart"])
        self.assertFalse(disk["notify_on_topmost"])
        self.assertEqual(disk["hotkey"], "ctrl+space")

        cached = config_manager.get()
        self.assertEqual(cached.language, "en")
        self.assertTrue(cached.autostart)
        self.assertFalse(cached.notify_on_topmost)

    def test_update_kwargs_wins_over_disk_conflict(self):
        self._write_disk({
            "hotkey": "ctrl+space",
            "autostart": False,
            "notify_on_topmost": True,
            "language": "zh_CN",
        })
        config_manager.load()

        # 另一进程改了 language、hotkey、autostart
        self._write_disk({
            "hotkey": "ctrl+f1",
            "autostart": True,
            "notify_on_topmost": True,
            "language": "en",
        })

        # language 与旧缓存相同但与磁盘冲突，hotkey 与两者都不同：均应以 kwargs 为准
        self.assertTrue(config_manager.update(language="zh_CN", hotkey="ctrl+f9"))

        disk = self._read_disk()
        self.assertEqual(disk["language"], "zh_CN")
        self.assertEqual(disk["hotkey"], "ctrl+f9")
        self.assertTrue(disk["autostart"])

        cached = config_manager.get()
        self.assertEqual(cached.language, "zh_CN")
        self.assertEqual(cached.hotkey, "ctrl+f9")
        self.assertTrue(cached.autostart)

    def test_update_noop_still_syncs_disk_changes_into_cache(self):
        from unittest.mock import patch

        self._write_disk({
            "hotkey": "ctrl+space",
            "autostart": False,
            "notify_on_topmost": True,
            "language": "zh_CN",
        })
        config_manager.load()

        self._write_disk({
            "hotkey": "ctrl+space",
            "autostart": True,
            "notify_on_topmost": True,
            "language": "en",
        })

        with patch.object(config_manager, "save", wraps=config_manager.save) as mock_save:
            self.assertTrue(config_manager.update(notify_on_topmost=True))
            mock_save.assert_not_called()

        cached = config_manager.get()
        self.assertEqual(cached.language, "en")
        self.assertTrue(cached.autostart)
        self.assertTrue(cached.notify_on_topmost)

    def test_update_with_corrupt_disk_file_falls_back_to_cache(self):
        self._write_disk({
            "hotkey": "ctrl+f9",
            "autostart": False,
            "notify_on_topmost": True,
            "language": "zh_CN",
        })
        config_manager.load()

        with open(self.config_file, "w", encoding="utf-8") as f:
            f.write("{corrupt json")

        self.assertTrue(config_manager.update(notify_on_topmost=False))

        disk = self._read_disk()
        self.assertEqual(disk["hotkey"], "ctrl+f9")
        self.assertFalse(disk["notify_on_topmost"])
        self.assertEqual(config_manager.get().hotkey, "ctrl+f9")
        self.assertFalse(config_manager.get().notify_on_topmost)

        # 非对象 JSON 根同样按损坏处理，不崩溃、保留缓存并落盘
        with open(self.config_file, "w", encoding="utf-8") as f:
            f.write("[1, 2, 3]")

        self.assertTrue(config_manager.update(notify_on_topmost=True))
        disk = self._read_disk()
        self.assertEqual(disk["hotkey"], "ctrl+f9")
        self.assertTrue(disk["notify_on_topmost"])

    def test_update_with_missing_disk_file_keeps_cache(self):
        config_manager._config_cache = config_manager.AppConfig(hotkey="ctrl+f12")
        self.assertFalse(os.path.exists(self.config_file))

        self.assertTrue(config_manager.update(notify_on_topmost=False))

        disk = self._read_disk()
        self.assertEqual(disk["hotkey"], "ctrl+f12")
        self.assertFalse(disk["notify_on_topmost"])

    def test_update_save_failure_rolls_back_to_merged_state(self):
        from unittest.mock import patch

        self._write_disk({
            "hotkey": "ctrl+space",
            "autostart": False,
            "notify_on_topmost": True,
            "language": "zh_CN",
        })
        config_manager.load()

        self._write_disk({
            "hotkey": "ctrl+space",
            "autostart": True,
            "notify_on_topmost": True,
            "language": "en",
        })

        notified = []
        config_manager.on_change(notified.append)
        try:
            with patch.object(config_manager, "save", return_value=False):
                ok = config_manager.update(notify_on_topmost=False)
        finally:
            config_manager._change_callbacks.remove(notified.append)

        self.assertFalse(ok)
        self.assertEqual(notified, [])
        cached = config_manager.get()
        self.assertTrue(cached.notify_on_topmost)
        self.assertEqual(cached.language, "en")
        self.assertTrue(cached.autostart)

    def test_update_rejected_value_still_applies_valid_fields_and_preserves_disk(self):
        self._write_disk({
            "hotkey": "ctrl+space",
            "autostart": False,
            "notify_on_topmost": True,
            "language": "zh_CN",
        })
        config_manager.load()

        self._write_disk({
            "hotkey": "ctrl+space",
            "autostart": True,
            "notify_on_topmost": True,
            "language": "en",
        })

        ok = config_manager.update(language="invalid_lang", notify_on_topmost=False)
        self.assertFalse(ok)

        disk = self._read_disk()
        self.assertEqual(disk["language"], "en")
        self.assertTrue(disk["autostart"])
        self.assertFalse(disk["notify_on_topmost"])

        cached = config_manager.get()
        self.assertEqual(cached.language, "en")
        self.assertTrue(cached.autostart)
        self.assertFalse(cached.notify_on_topmost)


if __name__ == "__main__":
    unittest.main()
