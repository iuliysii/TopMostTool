"""第十轮审计回归测试：win/cmd/super+space 纳入系统保留快捷键表。"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config.config_manager import AppConfig, RESERVED_HOTKEYS, validate_hotkey


class TestWinSpaceReservedHotkey(unittest.TestCase):
    """win/cmd/super+space 属于三平台系统保留组合，必须拒绝且不误伤合法热键。"""

    def test_win_cmd_super_space_rejected(self):
        self.assertIn("win+space", RESERVED_HOTKEYS)
        for hotkey in ("win+space", "cmd+space", "super+space", "Win+Space", "CMD+SPACE"):
            with self.subTest(hotkey=hotkey):
                self.assertFalse(validate_hotkey(hotkey))

    def test_app_config_win_space_falls_back_to_ctrl_space(self):
        for hotkey in ("win+space", "cmd+space", "super+space"):
            with self.subTest(hotkey=hotkey):
                cfg = AppConfig(hotkey=hotkey)
                self.assertEqual(cfg.hotkey, "ctrl+space")

        cfg_from_dict = AppConfig.from_dict({"hotkey": "win+space"})
        self.assertEqual(cfg_from_dict.hotkey, "ctrl+space")

    def test_valid_hotkeys_not_affected(self):
        for hotkey in ("ctrl+space", "win+t", "alt+space"):
            with self.subTest(hotkey=hotkey):
                self.assertTrue(validate_hotkey(hotkey))
                self.assertEqual(AppConfig(hotkey=hotkey).hotkey, hotkey)


if __name__ == "__main__":
    unittest.main()
