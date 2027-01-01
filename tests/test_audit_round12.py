"""第十二轮审计回归测试：config_manager._update_locked 仅允许更新可写配置字段白名单。"""

import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import config_manager


class TestConfigUpdateWhitelist(unittest.TestCase):
    """update() 仅接受可写配置字段白名单，拒绝 version、ClassVar、方法名与未知键。"""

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

    def test_writable_fields_whitelist(self):
        self.assertEqual(
            config_manager.AppConfig.writable_fields(),
            frozenset({"hotkey", "autostart", "notify_on_topmost", "language"}),
        )

    def test_update_version_rejected_and_preserves_instance_and_disk(self):
        initial_disk = self._seed_disk()
        with open(self.config_file, "r", encoding="utf-8") as f:
            initial_raw = f.read()

        notified = []
        config_manager.on_change(notified.append)
        try:
            with patch.object(config_manager, "save", wraps=config_manager.save) as mock_save:
                with self.assertLogs(config_manager.log, level="WARNING"):
                    ok = config_manager.update(version="9.9.9")
                mock_save.assert_not_called()
        finally:
            config_manager._change_callbacks.remove(notified.append)

        self.assertFalse(ok)
        self.assertEqual(notified, [])
        self.assertEqual(config_manager.get().version, config_manager.AppConfig.version)
        with open(self.config_file, "r", encoding="utf-8") as f:
            self.assertEqual(f.read(), initial_raw)
        self.assertEqual(self._read_disk(), initial_disk)

    def test_update_classvar_rejected_without_instance_shadowing(self):
        self._seed_disk()
        cfg = config_manager.get()

        with self.assertLogs(config_manager.log, level="WARNING"):
            ok_lang = config_manager.update(VALID_LANGUAGES=("en",))
        with self.assertLogs(config_manager.log, level="WARNING"):
            ok_hk = config_manager.update(VALID_HOTKEYS=("ctrl+f1",))

        self.assertFalse(ok_lang)
        self.assertFalse(ok_hk)
        self.assertNotIn("VALID_LANGUAGES", cfg.__dict__)
        self.assertNotIn("VALID_HOTKEYS", cfg.__dict__)
        self.assertEqual(cfg.VALID_LANGUAGES, config_manager.AppConfig.VALID_LANGUAGES)
        self.assertEqual(cfg.VALID_HOTKEYS, config_manager.AppConfig.VALID_HOTKEYS)

    def test_update_method_and_unknown_key_rejected(self):
        self._seed_disk()
        cfg = config_manager.get()

        for bad_key, bad_val in (
            ("to_dict", lambda: {}),
            ("from_dict", lambda d: d),
            ("validate_and_fix", lambda: []),
            ("writable_fields", lambda: frozenset()),
            ("unknown_setting", "abc"),
        ):
            with self.subTest(key=bad_key):
                with self.assertLogs(config_manager.log, level="WARNING"):
                    ok = config_manager.update(**{bad_key: bad_val})
                self.assertFalse(ok)
                self.assertNotIn(bad_key, cfg.__dict__)

    def test_mixed_update_persists_valid_key_and_returns_false(self):
        self._seed_disk(language="zh_CN")

        notified = []
        config_manager.on_change(notified.append)
        try:
            with self.assertLogs(config_manager.log, level="WARNING"):
                ok = config_manager.update(language="en", version="x")
        finally:
            config_manager._change_callbacks.remove(notified.append)

        self.assertFalse(ok)
        self.assertEqual(len(notified), 1)
        cfg = config_manager.get()
        self.assertEqual(cfg.language, "en")
        self.assertEqual(cfg.version, config_manager.AppConfig.version)

        disk = self._read_disk()
        self.assertEqual(disk["language"], "en")
        self.assertEqual(disk["version"], config_manager.AppConfig.version)


if __name__ == "__main__":
    unittest.main()
