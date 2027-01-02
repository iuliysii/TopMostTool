"""第十三轮审计回归测试：validate_hotkey 拒绝含空段的快捷键字符串。"""

import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import config_manager


class TestValidateHotkeyEmptySegments(unittest.TestCase):
    """按 '+' 拆分后任一段去空白为空的快捷键必须被拒绝，且不误伤合法写法。"""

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

    def _seed_disk(self, **overrides) -> dict:
        cfg = config_manager.AppConfig(**overrides)
        self.assertTrue(config_manager.save(cfg))
        with open(self.config_file, "r", encoding="utf-8") as f:
            return json.load(f)

    def _read_disk(self) -> dict:
        with open(self.config_file, "r", encoding="utf-8") as f:
            return json.load(f)

    def test_validate_hotkey_rejects_empty_segments(self):
        for hotkey in ("alt++t", "alt+t+", "+alt+t", "ctrl++space", "alt+ +t"):
            with self.subTest(hotkey=hotkey):
                self.assertFalse(config_manager.validate_hotkey(hotkey))

    def test_validate_hotkey_accepts_valid_hotkeys(self):
        for hotkey in ("alt+t", "ctrl+space", "alt + t", "t+alt"):
            with self.subTest(hotkey=hotkey):
                self.assertTrue(config_manager.validate_hotkey(hotkey))

    def test_app_config_empty_segment_falls_back_to_default(self):
        cfg = config_manager.AppConfig(hotkey="alt++t")
        self.assertEqual(cfg.hotkey, "ctrl+space")

    def test_update_empty_segment_hotkey_rejected_and_disk_unchanged(self):
        initial_disk = self._seed_disk(hotkey="alt+t")
        with open(self.config_file, "r", encoding="utf-8") as f:
            initial_raw = f.read()

        notified = []
        config_manager.on_change(notified.append)
        try:
            with patch.object(config_manager, "save", wraps=config_manager.save) as mock_save:
                with self.assertLogs(config_manager.log, level="WARNING"):
                    ok = config_manager.update(hotkey="alt++t")
                mock_save.assert_not_called()
        finally:
            config_manager._change_callbacks.remove(notified.append)

        self.assertFalse(ok)
        self.assertEqual(notified, [])
        self.assertEqual(config_manager.get().hotkey, "alt+t")
        with open(self.config_file, "r", encoding="utf-8") as f:
            self.assertEqual(f.read(), initial_raw)
        self.assertEqual(self._read_disk(), initial_disk)


if __name__ == "__main__":
    unittest.main()
