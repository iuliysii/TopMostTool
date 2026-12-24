"""
Linux 窗口管理器
基于 EWMH (Extended Window Manager Hints) 和 python-xlib 实现
支持大多数符合 EWMH 规范的窗口管理器 (GNOME, KDE, Xfce, etc.)
"""

import logging
import os
import threading
import time
from typing import List, Optional

from platforms.base import WindowManager

try:
    from Xlib import X, display
    from Xlib.error import BadWindow
    from Xlib.protocol import event
    from ewmh import EWMH
except ImportError as e:
    raise ImportError(
        "无法导入 X11 相关库\n"
        "请运行：pip install python-xlib ewmh\n"
        "注意：需要 X11 环境\n"
        f"原始错误：{e}"
    ) from e

log = logging.getLogger(__name__)

# Window managers apply _NET_WM_STATE asynchronously (about 2 ms on openbox).
_WM_STATE_POLL_TIMEOUT = 0.3
_WM_STATE_POLL_INTERVAL = 0.01
_EXCLUDED_WINDOW_TYPES = frozenset({
    "_NET_WM_WINDOW_TYPE_DESKTOP",
    "_NET_WM_WINDOW_TYPE_DOCK",
    "_NET_WM_WINDOW_TYPE_NOTIFICATION",
    "_NET_WM_WINDOW_TYPE_SPLASH",
})


class LinuxWindowManager(WindowManager):
    """Linux 窗口管理器实现 (基于 EWMH)"""
    
    def __init__(self):
        self._lock = threading.RLock()
        try:
            self._display = display.Display()
            self._ewmh = EWMH(self._display)
            self._screen = self._display.screen()
            self._root = self._screen.root
        except Exception as e:
            raise RuntimeError(f"无法连接到 X11 显示服务器: {e}") from e
    
    def _get_window_title(self, window) -> str:
        """获取窗口标题"""
        try:
            title = self._ewmh.getWmName(window)
            if not title:
                title = window.get_wm_name()
            if title:
                if isinstance(title, bytes):
                    return title.decode('utf-8', errors='ignore')
                return str(title)
        except Exception:
            pass
        return ""
    
    def _get_window_pid(self, window) -> int:
        """获取窗口 PID"""
        try:
            pid = self._ewmh.getWmPid(window)
            return pid if pid else 0
        except Exception:
            return 0
    
    def _excluded_window_reason(self, window) -> Optional[str]:
        """判断活动窗口是否应排除。查不清时保守放行，避免误杀正常窗口。"""
        try:
            types = self._ewmh.getWmWindowType(window, str=True) or []
        except Exception as e:
            log.warning(f"获取窗口类型失败，保守放行类型检查 wid={getattr(window, 'id', '?')}: {e}")
            types = []
        for window_type in types:
            if window_type in _EXCLUDED_WINDOW_TYPES:
                return f"系统窗口({window_type})"

        try:
            pid = self._get_window_pid(window)
        except Exception as e:
            log.warning(f"获取窗口进程 PID 失败，保守放行进程检查 wid={getattr(window, 'id', '?')}: {e}")
            pid = 0
        if pid and pid == os.getpid():
            return f"本进程窗口(pid={pid})"
        return None

    def get_foreground_window(self) -> tuple[int, str]:
        """获取当前焦点窗口（排除桌面/面板/通知及本进程窗口）"""
        with self._lock:
            try:
                window = self._ewmh.getActiveWindow()
                if window is None:
                    log.warning("无法获取活动窗口")
                    return 0, ""
                
                window_id = window.id
                title = self._get_window_title(window)
                reason = self._excluded_window_reason(window)
                if reason is not None:
                    log.warning(
                        f"忽略受排除的前台窗口 [{reason}]: wid={window_id}  title={title!r}"
                    )
                    return 0, ""
                
                log.info(f"当前焦点窗口: wid={window_id}  title={title!r}")
                return window_id, title
            except Exception as e:
                log.error(f"get_foreground_window 异常: {e}")
                return 0, ""
    
    def _window_is_above(self, window) -> bool:
        states = self._ewmh.getWmState(window, str=True) or []
        return '_NET_WM_STATE_ABOVE' in states

    def _wait_for_above(self, window, expected: bool) -> bool:
        """Poll _NET_WM_STATE until it matches expected or the timeout elapses.

        每次回读单独加锁，睡眠期间释放锁，避免 set_topmost 把其它 X11 调用堵住最多约 300 ms。
        """
        deadline = time.monotonic() + _WM_STATE_POLL_TIMEOUT
        while True:
            with self._lock:
                if getattr(self, "_display", None) is None:
                    raise RuntimeError("X11 display is closed")
                actual = self._window_is_above(window)
            if actual == expected or time.monotonic() >= deadline:
                return actual
            time.sleep(_WM_STATE_POLL_INTERVAL)

    def query_topmost(self, hwnd: int) -> Optional[bool]:
        """查询窗口是否置顶。查询失败返回 None，避免与明确的 False 混淆。"""
        with self._lock:
            try:
                window = self._display.create_resource_object('window', hwnd)
                return self._window_is_above(window)
            except Exception as e:
                log.error(f"query_topmost 异常 hwnd={hwnd}: {e}")
                return None

    def is_topmost(self, hwnd: int) -> bool:
        """判断窗口是否置顶"""
        result = self.query_topmost(hwnd)
        return bool(result)
    
    def set_topmost(self, hwnd: int, on: bool) -> bool:
        """设置窗口置顶状态"""
        try:
            with self._lock:
                window = self._display.create_resource_object('window', hwnd)
                title = self._get_window_title(window)
                action = "置顶" if on else "取消置顶"

                currently_above = self._window_is_above(window)

                if on:
                    if not currently_above:
                        self._ewmh.setWmState(window, 1, '_NET_WM_STATE_ABOVE')
                        self._ewmh.display.flush()
                else:
                    if currently_above:
                        self._ewmh.setWmState(window, 0, '_NET_WM_STATE_ABOVE')
                        self._ewmh.display.flush()

            # 回读验证：WM 异步应用 _NET_WM_STATE，立即回读可能仍是旧状态。
            # 轮询在锁外进行，避免堵住前台查询和托盘菜单。
            try:
                actual = self._wait_for_above(window, on)
            except Exception as e:
                log.warning(
                    f"{action}后无法回读置顶状态，按操作已发出处理: wid={hwnd} title={title!r}: {e}"
                )
                return True
            if actual != on:
                log.warning(f"{action}未生效: wid={hwnd} title={title!r} actual_above={actual}")
                return False
            log.info(f"{action}成功: wid={hwnd}  title={title!r}")
            return True
        except Exception as e:
            log.error(f"set_topmost 异常 hwnd={hwnd}: {e}")
            return False
    
    def get_window_pid(self, hwnd: int) -> int:
        with self._lock:
            try:
                window = self._display.create_resource_object('window', hwnd)
                return self._get_window_pid(window)
            except Exception:
                return 0

    def is_window_valid(self, hwnd: int, pid: int = 0) -> bool:
        if not hwnd:
            return False
        with self._lock:
            if getattr(self, "_display", None) is None:
                raise RuntimeError("X11 display is closed")
            try:
                window = self._display.create_resource_object('window', hwnd)
                # 读属性验证窗口还存在（已销毁会抛 BadWindow）
                window.get_attributes()
            except BadWindow:
                return False
            if pid:
                current_pid = self._get_window_pid(window)
                # pid 读不到时不能当成句柄复用
                if current_pid and current_pid != pid:
                    return False
            return True

    def get_topmost_windows(self) -> List[dict]:
        """获取所有置顶窗口"""
        with self._lock:
            result: List[dict] = []
            
            try:
                windows = self._ewmh.getClientList() or []
                
                for window in windows:
                    try:
                        states = self._ewmh.getWmState(window, str=True) or []
                        if '_NET_WM_STATE_ABOVE' not in states:
                            continue
                        
                        title = self._get_window_title(window)
                        
                        pid = self._get_window_pid(window)
                        
                        result.append({
                            "hwnd": window.id,
                            "title": title,
                            "pid": pid
                        })
                    except Exception as e:
                        log.debug(f"处理窗口信息时跳过: {e}")
                
                log.info(f"当前置顶窗口数量: {len(result)}")
            except Exception as e:
                log.error(f"get_topmost_windows 异常: {e}")
            
            return result
    
    def close(self) -> None:
        """显式关闭 Display 连接（退出时调用，可重复调用）"""
        try:
            if hasattr(self, '_lock'):
                with self._lock:
                    if getattr(self, '_display', None) is not None:
                        self._display.close()
                        self._display = None
            elif getattr(self, '_display', None) is not None:
                self._display.close()
                self._display = None
        except Exception:
            pass

    def __del__(self):
        """清理资源"""
        self.close()
