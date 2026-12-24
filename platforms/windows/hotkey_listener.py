"""
Windows 快捷键监听器
基于 keyboard 库实现
"""

import logging
import threading
from typing import Callable, Optional

from platforms.base import HotkeyListener

try:
    import keyboard
except ImportError as e:
    raise ImportError(
        "无法导入 keyboard 库\n"
        "请运行：pip install keyboard>=0.13.5\n"
        f"原始错误：{e}"
    ) from e

log = logging.getLogger(__name__)

_KEY_ALIASES = {
    "super": "win",
    "meta": "win",
}


def _normalize_hotkey(hotkey: str) -> str:
    """将跨平台快捷键字符串归一为 keyboard 库在 Windows 上可识别的格式。

    逐段按 '+' 拆分、去首尾空白并转小写，仅将 super / meta 映射为 win，其余段原样保留。
    """
    parts = [
        _KEY_ALIASES.get(part, part)
        for part in (segment.strip().lower() for segment in hotkey.split("+"))
    ]
    return "+".join(parts)


class WindowsHotkeyListener(HotkeyListener):
    """Windows 快捷键监听器实现"""
    
    def __init__(self):
        self._hotkey: Optional[str] = None
        self._callback: Optional[Callable] = None
        self._hook: Optional[Callable] = None
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._lock = threading.Lock()
    
    @property
    def hotkey(self) -> Optional[str]:
        return self._hotkey
    
    def start(self, hotkey: str, callback: Callable) -> None:
        """启动监听。注册同步执行，失败抛错（不再在线程里被吞）。"""
        from config.config_manager import validate_hotkey

        normalized = _normalize_hotkey(hotkey)
        if not validate_hotkey(normalized):
            raise ValueError(f"无效快捷键: {hotkey!r}")
        with self._lock:
            if self._hook is not None:
                log.warning("HotkeyListener 已在运行，请先调用 stop()")
                return

            self._hotkey = normalized
            self._callback = callback
            self._stop_event.clear()
            try:
                self._register()
            except Exception:
                self._hotkey = None
                self._callback = None
                raise
            log.info(f"快捷键监听已启动: {self._hotkey!r}")
    
    def stop(self) -> None:
        """停止监听"""
        with self._lock:
            if self._hook is None:
                log.debug("HotkeyListener 未在运行，无需 stop")
                return
            self._stop_event.set()
            self._unregister()
        log.info("快捷键监听已停止")
    
    def update_hotkey(self, new_hotkey: str) -> None:
        """热更新快捷键。先注册新键、成功后才注销旧键；失败回滚并抛错。"""
        from config.config_manager import validate_hotkey

        normalized = _normalize_hotkey(new_hotkey)
        if not validate_hotkey(normalized):
            raise ValueError(f"无效快捷键: {new_hotkey!r}（保留旧快捷键）")
        new_hotkey = normalized
        with self._lock:
            old = self._hotkey
            old_hook = self._hook
            if new_hotkey == old:
                return
            # 先注册新键验证可用（keyboard 允许同回调多热键并存）
            self._hotkey = new_hotkey
            try:
                self._register()
            except Exception:
                self._hotkey = old
                self._hook = old_hook
                log.error(f"快捷键更新失败，已回滚为 {old!r}")
                raise
            new_hook = self._hook
            if old_hook is not None:
                try:
                    keyboard.remove_hotkey(old_hook)
                except Exception as e:
                    # 旧钩子没卸掉时必须撤回新钩子，否则新旧快捷键会同时生效
                    try:
                        if new_hook is not None:
                            keyboard.remove_hotkey(new_hook)
                    except Exception as rollback_error:
                        log.error(
                            f"回滚新快捷键钩子失败 {new_hotkey!r}: {rollback_error}"
                        )
                    self._hotkey = old
                    self._hook = old_hook
                    log.error(
                        f"注销旧快捷键失败，已回滚为 {old!r}: {e}"
                    )
                    raise
            self._hook = new_hook
        log.info(f"快捷键已更新: {old!r} → {new_hotkey!r}")
    
    def _register(self) -> None:
        """注册快捷键钩子"""
        if not self._hotkey or not self._callback:
            return
        self._hook = keyboard.add_hotkey(
            self._hotkey,
            self._on_triggered,
            suppress=False,
        )
        log.debug(f"已注册快捷键: {self._hotkey!r}")
    
    def _unregister(self) -> None:
        """注销快捷键钩子"""
        if self._hook is None and not self._hotkey:
            return
        try:
            if self._hook is not None:
                keyboard.remove_hotkey(self._hook)
            else:
                keyboard.remove_hotkey(self._hotkey)
            log.debug(f"已注销快捷键: {self._hotkey!r}")
        except Exception as e:
            log.debug(f"注销快捷键时忽略异常 {self._hotkey!r}: {e}")
        finally:
            self._hook = None
    
    def _on_triggered(self) -> None:
        """快捷键触发回调"""
        log.info(f"快捷键触发: {self._hotkey!r}")
        threading.Thread(
            target=self._safe_callback,
            name="HotkeyCallbackThread",
            daemon=True,
        ).start()
    
    def _safe_callback(self) -> None:
        """安全执行回调"""
        try:
            if self._callback:
                self._callback()
        except Exception as e:
            log.error(f"快捷键回调执行异常: {e}")
    
