"""
Windows 窗口管理器
基于 pywin32 实现
"""

import ctypes
import logging
import os
import sys
from typing import List, Optional

from platforms.base import WindowManager

try:
    import win32con
    import win32gui
    import win32process
except ImportError as e:
    raise ImportError(
        f"无法导入 pywin32（当前 Python {sys.version_info.major}.{sys.version_info.minor}）\n"
        f"请运行：pip install \"pywin32>=311\"\n"
        f"原始错误：{e}"
    ) from e

log = logging.getLogger(__name__)

HWND_TOPMOST = -1
HWND_NOTOPMOST = -2
SWP_FLAGS = win32con.SWP_NOMOVE | win32con.SWP_NOSIZE | win32con.SWP_NOACTIVATE
WS_EX_TOPMOST = win32con.WS_EX_TOPMOST
_EXCLUDED_WINDOW_CLASSES = frozenset({
    "Shell_TrayWnd",
    "Shell_SecondaryTrayWnd",
    "Progman",
    "WorkerW",
})


class WindowsWindowManager(WindowManager):
    """Windows 窗口管理器实现"""
    
    def __init__(self):
        self._is_admin = self._check_admin()
    
    def _check_admin(self) -> bool:
        """检查是否有管理员权限"""
        try:
            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:
            return False
    
    def _get_window_title(self, hwnd: int) -> str:
        """安全获取窗口标题"""
        try:
            return win32gui.GetWindowText(hwnd)
        except Exception:
            return ""
    
    def _excluded_window_reason(
        self,
        hwnd: int,
        *,
        ex_style: Optional[int] = None,
        pid: Optional[int] = None,
    ) -> Optional[str]:
        """判断窗口是否命中排除规则，命中返回原因类别，否则返回 None。

        各项判定独立捕获异常：查不清时保守放行并记日志，避免误杀正常窗口。
        """
        try:
            class_name = win32gui.GetClassName(hwnd)
        except Exception as e:
            log.warning(f"获取窗口类名失败，保守放行类名检查 hwnd={hwnd}: {e}")
            class_name = ""
        if class_name in _EXCLUDED_WINDOW_CLASSES:
            return f"系统窗口({class_name})"

        if pid is None:
            try:
                _, pid = win32process.GetWindowThreadProcessId(hwnd)
            except Exception as e:
                log.warning(f"获取窗口进程 PID 失败，保守放行进程检查 hwnd={hwnd}: {e}")
                pid = None
        if pid is not None and pid == os.getpid():
            return f"本进程窗口(pid={pid})"

        if ex_style is None:
            try:
                ex_style = win32gui.GetWindowLong(hwnd, win32con.GWL_EXSTYLE)
            except Exception as e:
                log.warning(f"获取窗口扩展样式失败，保守放行工具窗口检查 hwnd={hwnd}: {e}")
                ex_style = None
        if (
            ex_style is not None
            and (ex_style & win32con.WS_EX_TOOLWINDOW)
            and not (ex_style & win32con.WS_EX_APPWINDOW)
        ):
            return "纯工具窗口(WS_EX_TOOLWINDOW)"

        return None

    def get_foreground_window(self) -> tuple[int, str]:
        """获取当前焦点窗口（排除任务栏/桌面、本进程与纯工具窗口）"""
        try:
            hwnd = win32gui.GetForegroundWindow()
            if not hwnd:
                log.warning("GetForegroundWindow 返回空句柄")
                return 0, ""
            title = self._get_window_title(hwnd)
            reason = self._excluded_window_reason(hwnd)
            if reason is not None:
                log.warning(
                    f"忽略受排除的前台窗口 [{reason}]: hwnd={hwnd}  title={title!r}"
                )
                return 0, ""
            log.info(f"当前焦点窗口: hwnd={hwnd}  title={title!r}")
            return hwnd, title
        except Exception as e:
            log.error(f"get_foreground_window 异常: {e}")
            return 0, ""
    
    def query_topmost(self, hwnd: int) -> Optional[bool]:
        """查询窗口是否置顶。查询失败返回 None，避免与明确的 False 混淆。"""
        try:
            ex_style = win32gui.GetWindowLong(hwnd, win32con.GWL_EXSTYLE)
            return bool(ex_style & WS_EX_TOPMOST)
        except Exception as e:
            log.error(f"query_topmost 异常 hwnd={hwnd}: {e}")
            return None

    def is_topmost(self, hwnd: int) -> bool:
        """判断窗口是否置顶"""
        result = self.query_topmost(hwnd)
        return bool(result)
    
    def set_topmost(self, hwnd: int, on: bool) -> bool:
        """设置窗口置顶状态"""
        if not hwnd:
            log.warning("set_topmost: hwnd 为空，跳过")
            return False
        
        insert_after = HWND_TOPMOST if on else HWND_NOTOPMOST
        action = "置顶" if on else "取消置顶"
        title = self._get_window_title(hwnd)
        
        try:
            if not win32gui.IsWindow(hwnd):
                log.warning(f"set_topmost: 无效窗口句柄 hwnd={hwnd}")
                return False
            win32gui.SetWindowPos(hwnd, insert_after, 0, 0, 0, 0, SWP_FLAGS)
            # 回读验证：SetWindowPos 不报错不等于生效（权限/UIPI 会静默失败）
            actual = self.query_topmost(hwnd)
            if actual is None:
                # 操作已发出但回读失败：报成功并纳入受管，避免窗口已置顶却无法从托盘取消
                log.warning(
                    f"{action}后无法回读置顶状态，按操作已发出处理: hwnd={hwnd} title={title!r}"
                )
                return True
            if actual != on:
                log.warning(f"{action}未生效: hwnd={hwnd} title={title!r} actual_topmost={actual}")
                if on and not self._is_admin:
                    raise PermissionError(
                        f"无法操作窗口: {title!r}，请以管理员运行"
                    )
                return False
            log.info(f"{action}成功: hwnd={hwnd}  title={title!r}")
            return True
        except PermissionError:
            raise
        except Exception as e:
            error_code = getattr(e, 'winerror', getattr(e, 'args', [None])[0])
            if error_code in (1400, 1401, 1402):
                log.warning(f"set_topmost: 无效窗口句柄 hwnd={hwnd}")
                return False
            log.error(f"set_topmost 异常 hwnd={hwnd}: {e}")
            if error_code == 5 and not self._is_admin:
                raise PermissionError(
                    f"无法操作窗口: {title!r}，请以管理员运行"
                ) from e
            return False
    
    def get_window_pid(self, hwnd: int) -> int:
        try:
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            return pid
        except Exception:
            return 0

    def is_window_valid(self, hwnd: int, pid: int = 0) -> bool:
        if not hwnd:
            return False
        # 查询异常向上抛出，由 prune / 取消置顶路径按“未知”保留记录
        if not win32gui.IsWindow(hwnd):
            return False
        if pid:
            try:
                _, current_pid = win32process.GetWindowThreadProcessId(hwnd)
            except Exception:
                raise
            # pid 读不到时不能当成句柄复用，否则会丢掉仍存活的受管窗口
            if current_pid and current_pid != pid:
                return False
        return True

    def get_topmost_windows(self) -> List[dict]:
        """获取所有置顶窗口"""
        result: List[dict] = []
        
        def _callback(hwnd: int, _) -> None:
            try:
                if not win32gui.IsWindowVisible(hwnd):
                    return
                title = self._get_window_title(hwnd)
                ex_style = win32gui.GetWindowLong(hwnd, win32con.GWL_EXSTYLE)
                if not (ex_style & WS_EX_TOPMOST):
                    return
                _, pid = win32process.GetWindowThreadProcessId(hwnd)
                if self._excluded_window_reason(hwnd, ex_style=ex_style, pid=pid):
                    return
                result.append({"hwnd": hwnd, "title": title, "pid": pid})
            except Exception as e:
                log.debug(f"枚举窗口跳过 hwnd={hwnd}: {e}")
        
        try:
            win32gui.EnumWindows(_callback, None)
        except Exception as e:
            log.error(f"get_topmost_windows EnumWindows 失败: {e}")
        
        log.info(f"当前置顶窗口数量: {len(result)}")
        return result
