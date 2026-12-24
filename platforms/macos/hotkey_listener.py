"""
macOS 快捷键监听器
基于 pynput 实现
"""

import logging
import threading
from typing import Callable, Optional, Set

from platforms.base import HotkeyListener

try:
    from pynput import keyboard
    from pynput.keyboard import Key, KeyCode
except ImportError as e:
    raise ImportError(
        "无法导入 pynput 库\n"
        "请运行：pip install pynput>=1.7.0\n"
        f"原始错误：{e}"
    ) from e

log = logging.getLogger(__name__)

# Shift+数字排上报的是符号字符（US 布局），配置/校验用的是数字本身，
# 不映射的话 ctrl+shift+1 这类合法快捷键永远触发不了（char 优先于 vk 表，
# vk 里明明有数字也轮不到）
_SHIFTED_DIGITS = {
    '!': '1', '@': '2', '#': '3', '$': '4', '%': '5',
    '^': '6', '&': '7', '*': '8', '(': '9', ')': '0',
}

_MACOS_VK_MAP = {
    0: 'a', 1: 's', 2: 'd', 3: 'f', 4: 'h', 5: 'g', 6: 'z', 7: 'x',
    8: 'c', 9: 'v', 11: 'b', 12: 'q', 13: 'w', 14: 'e', 15: 'r',
    16: 'y', 17: 't', 18: '1', 19: '2', 20: '3', 21: '4', 22: '6',
    23: '5', 24: '=', 25: '9', 26: '7', 27: '-', 28: '8', 29: '0',
    30: ']', 31: 'o', 32: 'u', 33: '[', 34: 'i', 35: 'p', 37: 'l',
    38: 'j', 39: "'", 40: 'k', 41: ';', 42: '\\', 43: ',', 44: '/',
    45: 'n', 46: 'm', 47: '.', 49: 'space', 50: '`',
    122: 'f1', 120: 'f2', 99: 'f3', 118: 'f4', 96: 'f5', 97: 'f6',
    98: 'f7', 100: 'f8', 101: 'f9', 109: 'f10', 103: 'f11', 111: 'f12',
}


class MacOSHotkeyListener(HotkeyListener):
    """macOS 快捷键监听器实现"""
    
    def __init__(self):
        self._hotkey: Optional[str] = None
        self._callback: Optional[Callable] = None
        self._listener: Optional[keyboard.Listener] = None
        self._callback_thread: Optional[threading.Thread] = None
        self._pressed_keys: Set = set()
        self._hotkey_active = False
        self._lock = threading.Lock()
    
    @property
    def hotkey(self) -> Optional[str]:
        return self._hotkey
    
    def start(self, hotkey: str, callback: Callable) -> None:
        """启动监听"""
        from config.config_manager import validate_hotkey

        normalized = hotkey.lower().strip()
        if not validate_hotkey(normalized):
            raise ValueError(f"无效快捷键: {hotkey!r}")
        with self._lock:
            if self._listener is not None:
                log.warning("HotkeyListener 已在运行，请先调用 stop()")
                return
            
            self._hotkey = normalized
            self._callback = callback
            self._pressed_keys.clear()
            self._hotkey_active = False
            
            self._listener = keyboard.Listener(
                on_press=self._on_press,
                on_release=self._on_release,
            )
            self._listener.start()
            log.info(f"快捷键监听已启动: {self._hotkey!r}")
    
    def stop(self) -> None:
        """停止监听"""
        with self._lock:
            if self._listener is None:
                log.debug("HotkeyListener 未在运行，无需 stop")
                return
            
            self._listener.stop()
            self._listener = None
            self._pressed_keys.clear()
            self._hotkey_active = False
        
        log.info("快捷键监听已停止")
    
    def update_hotkey(self, new_hotkey: str) -> None:
        """热更新快捷键"""
        new_hotkey = new_hotkey.lower().strip()
        from config.config_manager import validate_hotkey
        if not validate_hotkey(new_hotkey):
            raise ValueError(f"无效快捷键: {new_hotkey!r}（保留旧快捷键）")
        with self._lock:
            old = self._hotkey
            self._hotkey = new_hotkey
            self._pressed_keys.clear()
            self._hotkey_active = False
        log.info(f"快捷键已更新: {old!r} → {new_hotkey!r}")
    
    def _parse_hotkey(self) -> Set[str]:
        """解析快捷键字符串为按键集合"""
        if not self._hotkey:
            return set()
        aliases = {
            'option': 'alt',
            'command': 'cmd',
            'control': 'ctrl',
            # 对话框在 macOS 录制 Cmd 键得到 super、预设里有 win+t，
            # 物理键上报的是 cmd，不对齐这两个合法快捷键永远触发不了
            'win': 'cmd',
            'super': 'cmd',
            'escape': 'esc',
        }
        parts = (p.strip().lower() for p in self._hotkey.split('+'))
        return {aliases.get(p, p) for p in parts if p}
    
    def _key_to_name(self, key) -> str:
        """将按键转换为名称"""
        if isinstance(key, KeyCode):
            char = key.char
            if char in _SHIFTED_DIGITS:
                return _SHIFTED_DIGITS[char]
            if char and 32 <= ord(char) < 127:
                return char.lower()
            vk = key.vk
            if vk is not None and vk in _MACOS_VK_MAP:
                return _MACOS_VK_MAP[vk]
            if char and char.isprintable():
                return char.lower()
            return str(vk)
        
        if isinstance(key, Key):
            key_name = key.name.lower()
            if key_name.startswith('ctrl'):
                return 'ctrl'
            if key_name.startswith('alt') or key_name.startswith('option'):
                return 'alt'
            if key_name.startswith('shift'):
                return 'shift'
            if key_name.startswith('cmd'):
                return 'cmd'
            # pynput 键名带下划线，配置/校验用的是 pageup/pagedown，不对齐永远触发不了
            if key_name in ('page_up', 'page_down'):
                return key_name.replace('_', '')
            return key_name
        
        return str(key).lower()
    
    def _on_press(self, key) -> None:
        """按键按下事件"""
        key_name = self._key_to_name(key)
        triggered = False
        with self._lock:
            self._pressed_keys.add(key_name)
            required = self._parse_hotkey()
            # 触发后不清 _pressed_keys：修饰键还按着时松开主键再按应能再次触发
            # （toggle 取消置顶）；用 _hotkey_active 挡长按 auto-repeat 重复触发，
            # 任一必需键松开后在 _on_release 里复位。
            if required and required.issubset(self._pressed_keys) and not self._hotkey_active:
                log.info(f"快捷键触发: {self._hotkey!r}")
                self._hotkey_active = True
                triggered = True
        if triggered:
            thread = threading.Thread(
                target=self._safe_callback,
                name="HotkeyCallbackThread",
                daemon=True,
            )
            self._callback_thread = thread
            thread.start()
    
    def _on_release(self, key) -> None:
        """按键释放事件"""
        with self._lock:
            key_name = self._key_to_name(key)
            self._pressed_keys.discard(key_name)
            if key_name == 'cmd':
                self._pressed_keys &= {'ctrl', 'alt', 'shift', 'cmd', 'super'}
            if not self._parse_hotkey().issubset(self._pressed_keys):
                self._hotkey_active = False
    
    def _safe_callback(self) -> None:
        """安全执行回调"""
        try:
            if self._callback:
                self._callback()
        except Exception as e:
            log.error(f"快捷键回调执行异常: {e}")
