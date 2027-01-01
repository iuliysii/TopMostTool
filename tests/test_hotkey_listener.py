"""
test_hotkey_listener.py  —  快捷键监听器测试
"""

import contextlib
import importlib
import sys
import os
import types
import unittest
from unittest.mock import Mock, patch, MagicMock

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

    class _SyncThread:
        """同步执行回调的假线程，仅用于本测试类替换 threading.Thread。

        macOS Python 3.12 + PyObjC 下反复起回调线程会在 GC 时 abort（CI 实测），
        本组测试只验键名映射，回调改同步执行；生产代码线程逻辑不变。
        """

        def __init__(self, group=None, target=None, name=None, args=(), kwargs=None, daemon=None, **_extra):
            self._target = target
            self._args = args
            self._kwargs = kwargs or {}
            self.name = name
            self.daemon = daemon

        def start(self):
            if self._target is not None:
                self._target(*self._args, **self._kwargs)

        def join(self, timeout=None):
            pass

        def is_alive(self):
            return False

    def _assert_fires(self, listener, hotkey, keys):
        fired = []
        listener._hotkey = hotkey
        listener._callback = lambda: fired.append(1)
        listener._pressed_keys.clear()
        listener._hotkey_active = False
        # macOS Python 3.12 + PyObjC 下反复起回调线程会在 GC 时 abort（CI 实测），
        # 本组测试只验键名映射，回调改同步执行；生产代码线程逻辑不变。
        with patch("threading.Thread", self._SyncThread):
            for key in keys:
                listener._on_press(key)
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

    def test_linux_right_super_aliases(self):
        # Xorg 下右 Super 键 pynput 上报 Key.cmd_r，应能触发 super/win 快捷键
        from platforms.linux.hotkey_listener import LinuxHotkeyListener
        self._assert_fires(LinuxHotkeyListener(), "super+t", [Key.cmd_r, KeyCode.from_char('t')])
        self._assert_fires(LinuxHotkeyListener(), "win+t", [Key.cmd_r, KeyCode.from_char('t')])

    def test_shift_digit_fires(self):
        # Shift+数字排上报符号字符（! / (），配置写的是数字；
        # 不映射的话 ctrl+shift+1 校验合法却永远触发不了
        from platforms.linux.hotkey_listener import LinuxHotkeyListener
        from platforms.macos.hotkey_listener import MacOSHotkeyListener
        for listener in (LinuxHotkeyListener(), MacOSHotkeyListener()):
            self._assert_fires(listener, "ctrl+shift+1",
                               [Key.ctrl, Key.shift, KeyCode.from_char('!')])
            self._assert_fires(listener, "ctrl+shift+9",
                               [Key.ctrl, Key.shift, KeyCode.from_char('(')])

    def test_hold_modifier_repress_main_key_refires(self):
        # 按住 Ctrl 连按两次 Space 应触发两次（第二次取消置顶）；
        # 长按 Space 的 auto-repeat（无 release 的重复 press）只触发一次。
        from platforms.linux.hotkey_listener import LinuxHotkeyListener
        from platforms.macos.hotkey_listener import MacOSHotkeyListener
        for listener in (LinuxHotkeyListener(), MacOSHotkeyListener()):
            fired = []
            listener._hotkey = "ctrl+space"
            listener._callback = lambda: fired.append(1)
            with patch("threading.Thread", self._SyncThread):
                listener._on_press(Key.ctrl)
                listener._on_press(Key.space)
                listener._on_press(Key.space)  # auto-repeat，未松开
                listener._on_release(Key.space)
                listener._on_press(Key.space)  # Ctrl 还按着，再按应再触发
                listener._on_release(Key.space)
                listener._on_release(Key.ctrl)
            self.assertEqual(len(fired), 2, type(listener).__name__)


try:
    from ui.hotkey_dialog import _recorded_key_name
    _HAS_TK_DIALOG = True
except Exception:
    _HAS_TK_DIALOG = False


@unittest.skipUnless(_HAS_TK_DIALOG, "tkinter not available")
class TestHotkeyDialogRecording(unittest.TestCase):
    """对话框录制必须能录进校验合法的命名主键与 Shift+数字。

    以前 keysym 处理链只认修饰键/space/F 键/单字符，
    Ctrl+Home、Ctrl+Shift+1 按下去被直接丢弃、录制没反应。
    """

    def test_named_main_keys_recordable(self):
        cases = {
            'Home': 'home', 'End': 'end', 'Prior': 'pageup',
            'Next': 'pagedown', 'Insert': 'insert', 'Delete': 'delete',
            'BackSpace': 'backspace', 'Escape': 'esc', 'Tab': 'tab',
            'Return': 'enter', 'space': 'space', 'F9': 'f9', 't': 't',
            'KP_1': '1',
        }
        for keysym, expected in cases.items():
            self.assertEqual(_recorded_key_name(keysym), expected, keysym)

    def test_shift_digit_keysyms_record_as_digits(self):
        cases = {
            'exclam': '1', 'at': '2', 'numbersign': '3', 'dollar': '4',
            'percent': '5', 'asciicircum': '6', 'ampersand': '7',
            'asterisk': '8', 'parenleft': '9', 'parenright': '0',
        }
        for keysym, expected in cases.items():
            self.assertEqual(_recorded_key_name(keysym), expected, keysym)

    def test_modifiers_and_unrecordable(self):
        self.assertEqual(_recorded_key_name('Control_L'), 'ctrl')
        self.assertEqual(_recorded_key_name('Super_R'), 'super')
        self.assertIsNone(_recorded_key_name('Caps_Lock'))
        self.assertIsNone(_recorded_key_name('minus'))


@contextlib.contextmanager
def _load_module_with_stubs(module_name: str, stubs: dict):
    """临时注入依赖 stub 并重新加载目标模块，退出时完整还原 sys.modules。"""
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


class TestWindowsHotkeyNormalization(unittest.TestCase):
    """Windows 快捷键归一（super/meta -> win）跨平台回归测试。"""

    def _make_keyboard_stub(self):
        kb = types.ModuleType("keyboard")
        kb.add_hotkey = Mock(side_effect=lambda *args, **kwargs: object())
        kb.remove_hotkey = Mock()
        return kb

    def test_normalize_hotkey(self):
        """super/meta 映射为 win，其余键不变，去空格与转小写。"""
        kb_stub = self._make_keyboard_stub()
        with _load_module_with_stubs("platforms.windows.hotkey_listener", {"keyboard": kb_stub}) as mod:
            normalize = mod._normalize_hotkey
            self.assertEqual(normalize("super+t"), "win+t")
            self.assertEqual(normalize("meta+t"), "win+t")
            self.assertEqual(normalize("ctrl+space"), "ctrl+space")
            self.assertEqual(normalize("  Super + T  "), "win+t")
            self.assertEqual(normalize("  META + Shift + F9 "), "win+shift+f9")
            self.assertEqual(normalize(" CTRL + Space "), "ctrl+space")

    def test_start_super_hotkey_registers_win_hotkey(self):
        """stub keyboard 后 start('super+t') 必须向 add_hotkey 传入 'win+t'。"""
        kb_stub = self._make_keyboard_stub()
        with _load_module_with_stubs("platforms.windows.hotkey_listener", {"keyboard": kb_stub}) as mod:
            listener = mod.WindowsHotkeyListener()
            listener.start("super+t", Mock())

            kb_stub.add_hotkey.assert_called_once()
            self.assertEqual(kb_stub.add_hotkey.call_args[0][0], "win+t")
            self.assertEqual(listener.hotkey, "win+t")

            listener.update_hotkey("Meta + K")
            self.assertEqual(kb_stub.add_hotkey.call_count, 2)
            self.assertEqual(kb_stub.add_hotkey.call_args[0][0], "win+k")
            self.assertEqual(listener.hotkey, "win+k")

            listener.stop()
            self.assertGreaterEqual(kb_stub.remove_hotkey.call_count, 1)


if __name__ == "__main__":
    unittest.main()
