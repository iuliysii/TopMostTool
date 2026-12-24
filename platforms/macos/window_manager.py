"""
macOS 窗口管理器
基于 pyobjc 实现
"""

import logging
from typing import List, Optional

from platforms.base import WindowManager

try:
    from AppKit import NSWorkspace
    from Quartz import (
        CGWindowListCopyWindowInfo,
        kCGNullWindowID,
        CGWindowLevelForKey,
        kCGFloatingWindowLevelKey,
        kCGWindowListOptionOnScreenOnly,
        kCGWindowListExcludeDesktopElements,
    )
except ImportError as e:
    raise ImportError(
        "无法导入 pyobjc\n"
        "请运行：pip install pyobjc-framework-Quartz pyobjc-framework-Cocoa\n"
        f"原始错误：{e}"
    ) from e

log = logging.getLogger(__name__)

FLOATING_WINDOW_LEVEL = CGWindowLevelForKey(kCGFloatingWindowLevelKey)


class MacOSWindowManager(WindowManager):
    """macOS 窗口管理器实现（公有 API 不支持跨进程置顶，仅检测）"""

    supports_topmost = False
    
    def __init__(self):
        self._workspace = NSWorkspace.sharedWorkspace()
    
    def get_foreground_window(self) -> tuple[int, str]:
        """获取当前焦点窗口"""
        try:
            app = self._workspace.frontmostApplication()
            if app is None:
                log.warning("无法获取前台应用")
                return 0, ""
            
            pid = app.processIdentifier()
            title = self._get_app_title(app)
            
            log.info(f"当前焦点窗口: pid={pid}  title={title!r}")
            return pid, title
        except Exception as e:
            log.error(f"get_foreground_window 异常: {e}")
            return 0, ""
    
    def _get_app_title(self, app) -> str:
        """获取应用标题"""
        try:
            return app.localizedName() or ""
        except Exception:
            return ""
    
    def _lookup_window_info(self, pid: int) -> Optional[dict]:
        """获取指定 PID 的窗口信息。查询失败时向上抛出，由调用方决定如何处理。"""
        options = kCGWindowListOptionOnScreenOnly | kCGWindowListExcludeDesktopElements
        window_list = CGWindowListCopyWindowInfo(options, kCGNullWindowID)
        if not window_list:
            return None

        best_window = None
        min_level = None
        for window in window_list:
            window_pid = window.get('kCGWindowOwnerPID', 0)
            if window_pid == pid:
                level = window.get('kCGWindowLayer', 0)
                if min_level is None or level < min_level:
                    min_level = level
                    best_window = window
        return best_window

    def _get_window_info(self, pid: int) -> Optional[dict]:
        """获取指定 PID 的窗口信息"""
        try:
            return self._lookup_window_info(pid)
        except Exception as e:
            log.error(f"_get_window_info 异常 pid={pid}: {e}")
            return None
    
    def query_topmost(self, hwnd: int) -> Optional[bool]:
        """查询窗口是否置顶。查询失败返回 None，避免与明确的 False 混淆。"""
        try:
            window_info = self._lookup_window_info(hwnd)
            if window_info is None:
                # 窗口列表为空更像查询失败，不能当成“明确未置顶”
                options = kCGWindowListOptionOnScreenOnly | kCGWindowListExcludeDesktopElements
                window_list = CGWindowListCopyWindowInfo(options, kCGNullWindowID)
                if not window_list:
                    return None
                return False

            window_level = window_info.get('kCGWindowLayer', 0)
            return window_level >= FLOATING_WINDOW_LEVEL
        except Exception as e:
            log.error(f"query_topmost 异常 hwnd={hwnd}: {e}")
            return None

    def is_topmost(self, hwnd: int) -> bool:
        """判断窗口是否置顶"""
        result = self.query_topmost(hwnd)
        return bool(result)
    
    def set_topmost(self, hwnd: int, on: bool) -> bool:
        """设置窗口置顶状态"""
        action = "置顶" if on else "取消置顶"
        log.warning(
            f"macOS 公有 API 限制：不支持跨进程修改其他应用窗口层级，"
            f"无法{action}窗口 (pid={hwnd})"
        )
        return False
    
    def get_window_pid(self, hwnd: int) -> int:
        return hwnd  # macOS 以 pid 作为 hwnd

    def is_window_valid(self, hwnd: int, pid: int = 0) -> bool:
        # 查询异常向上抛出，避免把瞬时失败当成窗口已消失
        if not hwnd:
            return False
        window_info = self._lookup_window_info(hwnd)
        if window_info is not None:
            return True
        # 空列表更像权限/查询失败，不能当成该 pid 已退出
        options = kCGWindowListOptionOnScreenOnly | kCGWindowListExcludeDesktopElements
        window_list = CGWindowListCopyWindowInfo(options, kCGNullWindowID)
        if not window_list:
            raise RuntimeError("CGWindowListCopyWindowInfo returned no windows")
        return False

    def get_topmost_windows(self) -> List[dict]:
        """获取所有置顶窗口"""
        result: List[dict] = []
        
        try:
            options = kCGWindowListOptionOnScreenOnly | kCGWindowListExcludeDesktopElements
            window_list = CGWindowListCopyWindowInfo(options, kCGNullWindowID)
            if not window_list:
                return result
            
            seen_pids = set()
            for window in window_list:
                try:
                    window_level = window.get('kCGWindowLayer', 0)
                    if window_level < FLOATING_WINDOW_LEVEL or window_level >= 25:
                        continue
                    
                    pid = window.get('kCGWindowOwnerPID', 0)
                    if pid in seen_pids:
                        continue
                    
                    title = window.get('kCGWindowName') or window.get('kCGWindowOwnerName') or ''
                    
                    seen_pids.add(pid)
                    result.append({
                        "hwnd": pid,
                        "title": title,
                        "pid": pid
                    })
                except Exception as e:
                    log.debug(f"处理窗口信息时跳过: {e}")
            
            log.info(f"当前置顶窗口数量: {len(result)}")
        except Exception as e:
            log.error(f"get_topmost_windows 异常: {e}")
        
        return result
