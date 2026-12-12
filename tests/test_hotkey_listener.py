"""
test_hotkey_listener.py  —  快捷键监听器测试
"""

import sys
import os
import unittest
from unittest.mock import Mock, patch, MagicMock
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class TestWindowsHotkeyListener(unittest.TestCase):
    """Windows 快捷键监听器测试"""
    
    def setUp(self):
        """测试前准备"""
        if sys.platform != 'win32':
            self.skipTest("Windows only test")
    
    def test_init(self):
        """测试初始化"""
        from platforms.windows.hotkey_listener import WindowsHotkeyListener
        listener = WindowsHotkeyListener()
        
        self.assertIsNone(listener.hotkey)
        self.assertIsNone(listener._callback)
    
    def test_hotkey_property(self):
        """测试 hotkey 属性"""
        from platforms.windows.hotkey_listener import WindowsHotkeyListener
        listener = WindowsHotkeyListener()
        listener._hotkey = "ctrl+space"
        
        self.assertEqual(listener.hotkey, "ctrl+space")
    
    @patch('platforms.windows.hotkey_listener.keyboard')
    def test_start_registers_hotkey(self, mock_keyboard):
        """测试 start 同步注册钩子（不再起线程）"""
        from platforms.windows.hotkey_listener import WindowsHotkeyListener
        listener = WindowsHotkeyListener()
        callback = Mock()
        
        listener.start("ctrl+space", callback)
        
        self.assertIsNotNone(listener._hook)
        mock_keyboard.add_hotkey.assert_called_once()
        self.assertEqual(listener.hotkey, "ctrl+space")
        
        listener.stop()
    
    @patch('platforms.windows.hotkey_listener.keyboard')
    def test_stop_unregisters_hotkey(self, mock_keyboard):
        """测试 stop 注销钩子"""
        from platforms.windows.hotkey_listener import WindowsHotkeyListener
        listener = WindowsHotkeyListener()
        listener.start("ctrl+space", Mock())
        listener.stop()
        
        self.assertIsNone(listener._hook)
        mock_keyboard.remove_hotkey.assert_called_once()
    
    @patch('platforms.windows.hotkey_listener.keyboard')
    def test_update_hotkey(self, mock_keyboard):
        """测试热更新快捷键"""
        from platforms.windows.hotkey_listener import WindowsHotkeyListener
        listener = WindowsHotkeyListener()
        listener.start("ctrl+space", Mock())
        listener.update_hotkey("ctrl+f9")
        
        self.assertEqual(listener.hotkey, "ctrl+f9")
        
        listener.stop()


class TestHotkeyListenerInterface(unittest.TestCase):
    """快捷键监听器接口测试"""
    
    def test_abstract_methods_exist(self):
        """测试抽象方法存在"""
        from platforms.base import HotkeyListener
        
        required_methods = [
            'start',
            'stop',
            'update_hotkey',
            'hotkey',
        ]
        
        for method in required_methods:
            self.assertTrue(hasattr(HotkeyListener, method))


try:
    from pynput.keyboard import Key, KeyCode
    _HAS_PYNPUT = True
except Exception:
    _HAS_PYNPUT = False


@unittest.skipUnless(_HAS_PYNPUT, "pynput not installed (Windows CI)")
class TestPynputHotkeyNames(unittest.TestCase):
    """校验通过的快捷键必须能被 pynput 监听器实际触发（键名对齐）。"""

    def _assert_fires(self, listener, hotkey, keys):
        fired = []
        listener._hotkey = hotkey
        listener._callback = lambda: fired.append(1)
        listener._pressed_keys.clear()
        listener._hotkey_active = False
        for key in keys:
            listener._on_press(key)
        deadline = time.time() + 2
        while not fired and time.time() < deadline:
            time.sleep(0.01)
        self.assertTrue(fired, f"{type(listener).__name__} {hotkey!r} 未触发")

    def test_linux_pageup_pagedown(self):
        from platforms.linux.hotkey_listener import LinuxHotkeyListener
        self._assert_fires(LinuxHotkeyListener(), "ctrl+pageup", [Key.ctrl, Key.page_up])
        self._assert_fires(LinuxHotkeyListener(), "ctrl+pagedown", [Key.ctrl, Key.page_down])

    def test_macos_pageup_pagedown(self):
        from platforms.macos.hotkey_listener import MacOSHotkeyListener
        self._assert_fires(MacOSHotkeyListener(), "ctrl+pageup", [Key.ctrl, Key.page_up])
        self._assert_fires(MacOSHotkeyListener(), "ctrl+pagedown", [Key.ctrl, Key.page_down])

    def test_macos_cmd_aliases(self):
        # 对话框录制 Cmd 得到 super、预设含 win+t，物理键上报 cmd
        from platforms.macos.hotkey_listener import MacOSHotkeyListener
        self._assert_fires(MacOSHotkeyListener(), "super+t", [Key.cmd, KeyCode.from_char('t')])
        self._assert_fires(MacOSHotkeyListener(), "win+t", [Key.cmd, KeyCode.from_char('t')])
        self._assert_fires(MacOSHotkeyListener(), "ctrl+escape", [Key.ctrl, Key.esc])

    def test_hold_modifier_repress_main_key_refires(self):
        # 按住 Ctrl 连按两次 Space 应触发两次（第二次取消置顶）；
        # 长按 Space 的 auto-repeat（无 release 的重复 press）只触发一次。
        from platforms.linux.hotkey_listener import LinuxHotkeyListener
        from platforms.macos.hotkey_listener import MacOSHotkeyListener
        for listener in (LinuxHotkeyListener(), MacOSHotkeyListener()):
            fired = []
            listener._hotkey = "ctrl+space"
            listener._callback = lambda: fired.append(1)
            listener._on_press(Key.ctrl)
            listener._on_press(Key.space)
            listener._on_press(Key.space)  # auto-repeat，未松开
            listener._on_release(Key.space)
            listener._on_press(Key.space)  # Ctrl 还按着，再按应再触发
            listener._on_release(Key.space)
            listener._on_release(Key.ctrl)
            deadline = time.time() + 2
            while len(fired) < 2 and time.time() < deadline:
                time.sleep(0.01)
            time.sleep(0.1)
            self.assertEqual(len(fired), 2, type(listener).__name__)


if __name__ == "__main__":
    unittest.main()
