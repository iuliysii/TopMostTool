"""
test_window_manager.py  —  窗口管理器测试
"""

import contextlib
import importlib
import sys
import os
import types
import unittest
from unittest.mock import Mock, patch, MagicMock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class TestWindowsWindowManager(unittest.TestCase):
    """Windows 窗口管理器测试"""
    
    def setUp(self):
        """测试前准备"""
        if sys.platform != 'win32':
            self.skipTest("Windows only test")
    
    def test_get_foreground_window_returns_tuple(self):
        """测试获取前台窗口返回元组"""
        from platforms.windows.window_manager import WindowsWindowManager
        wm = WindowsWindowManager()
        
        hwnd, title = wm.get_foreground_window()
        
        self.assertIsInstance(hwnd, int)
        self.assertIsInstance(title, str)
    
    def test_is_topmost_returns_bool(self):
        """测试 is_topmost 返回布尔值"""
        from platforms.windows.window_manager import WindowsWindowManager
        wm = WindowsWindowManager()
        
        result = wm.is_topmost(0)
        
        self.assertIsInstance(result, bool)
    
    def test_get_topmost_windows_returns_list(self):
        """测试获取置顶窗口返回列表"""
        from platforms.windows.window_manager import WindowsWindowManager
        wm = WindowsWindowManager()
        
        result = wm.get_topmost_windows()
        
        self.assertIsInstance(result, list)
    
    def test_toggle_topmost(self):
        """测试切换置顶状态"""
        from platforms.windows.window_manager import WindowsWindowManager
        wm = WindowsWindowManager()
        
        # hwnd=0 无效，set_topmost 失败，toggle 按约定返回 None（不假报状态）
        result = wm.toggle_topmost(0)
        self.assertIsNone(result)


class TestWindowManagerInterface(unittest.TestCase):
    """窗口管理器接口测试"""
    
    def test_abstract_methods_exist(self):
        """测试抽象方法存在"""
        from platforms.base import WindowManager
        
        required_methods = [
            'get_foreground_window',
            'is_topmost',
            'set_topmost',
            'get_topmost_windows',
        ]
        
        for method in required_methods:
            self.assertTrue(hasattr(WindowManager, method))
    
    def test_toggle_topmost_implementation(self):
        """测试 toggle_topmost 默认实现"""
        from platforms.base import WindowManager
        
        class MockWindowManager(WindowManager):
            def get_foreground_window(self):
                return 123, "Test Window"
            
            def is_topmost(self, hwnd):
                return False
            
            def set_topmost(self, hwnd, on):
                return True
            
            def get_topmost_windows(self):
                return []
        
        wm = MockWindowManager()
        result = wm.toggle_topmost(123)
        
        self.assertTrue(result)
    
    def test_clear_all_topmost(self):
        """测试清除所有置顶"""
        from platforms.base import WindowManager
        
        class MockWindowManager(WindowManager):
            def __init__(self):
                self.set_topmost_calls = []
            
            def get_foreground_window(self):
                return 0, ""
            
            def is_topmost(self, hwnd):
                return False
            
            def set_topmost(self, hwnd, on):
                self.set_topmost_calls.append((hwnd, on))
            
            def get_topmost_windows(self):
                return [
                    {"hwnd": 1, "title": "Window 1"},
                    {"hwnd": 2, "title": "Window 2"},
                ]
        
        wm = MockWindowManager()
        wm.clear_all_topmost()
        
        self.assertEqual(len(wm.set_topmost_calls), 2)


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


class TestGetTopmostWindowsUntitledStubbed(unittest.TestCase):
    """使用 stub 跨平台验证无标题置顶窗口不被标题过滤丢弃，且保留其余过滤。"""

    def test_windows_get_topmost_windows_includes_untitled_and_keeps_filters(self):
        WS_EX_TOPMOST = 0x0008
        WS_EX_TOOLWINDOW = 0x00000080
        WS_EX_APPWINDOW = 0x00040000
        GWL_EXSTYLE = -20

        other_pid = os.getpid() + 1000
        windows = {
            101: {"visible": True, "title": "", "ex_style": WS_EX_TOPMOST, "pid": other_pid, "cls": "CustomWnd"},
            102: {"visible": True, "title": "   ", "ex_style": WS_EX_TOPMOST, "pid": other_pid, "cls": "CustomWnd"},
            103: {"visible": True, "title": "Notepad", "ex_style": WS_EX_TOPMOST, "pid": other_pid, "cls": "Notepad"},
            104: {
                "visible": True,
                "title": "",
                "ex_style": WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_APPWINDOW,
                "pid": other_pid,
                "cls": "AppToolWnd",
            },
            # 以下窗口应被现有过滤条件排除
            201: {"visible": False, "title": "Hidden", "ex_style": WS_EX_TOPMOST, "pid": other_pid, "cls": "Hidden"},
            202: {"visible": True, "title": "Normal", "ex_style": 0, "pid": other_pid, "cls": "Normal"},
            203: {
                "visible": True,
                "title": "",
                "ex_style": WS_EX_TOPMOST | WS_EX_TOOLWINDOW,
                "pid": other_pid,
                "cls": "ToolOnly",
            },
            204: {"visible": True, "title": "Self", "ex_style": WS_EX_TOPMOST, "pid": os.getpid(), "cls": "SelfWnd"},
            205: {"visible": True, "title": "", "ex_style": WS_EX_TOPMOST, "pid": other_pid, "cls": "Shell_TrayWnd"},
            206: {"visible": True, "title": "", "ex_style": WS_EX_TOPMOST, "pid": other_pid, "cls": "Progman"},
        }

        win32con = types.ModuleType("win32con")
        win32con.SWP_NOMOVE = 0x0002
        win32con.SWP_NOSIZE = 0x0001
        win32con.SWP_NOACTIVATE = 0x0010
        win32con.WS_EX_TOPMOST = WS_EX_TOPMOST
        win32con.GWL_EXSTYLE = GWL_EXSTYLE
        win32con.WS_EX_TOOLWINDOW = WS_EX_TOOLWINDOW
        win32con.WS_EX_APPWINDOW = WS_EX_APPWINDOW

        win32gui = types.ModuleType("win32gui")
        win32gui.IsWindowVisible = lambda hwnd: windows[hwnd]["visible"]
        win32gui.GetWindowText = lambda hwnd: windows[hwnd]["title"]
        win32gui.GetWindowLong = lambda hwnd, idx: windows[hwnd]["ex_style"] if idx == GWL_EXSTYLE else 0
        win32gui.GetClassName = lambda hwnd: windows[hwnd]["cls"]

        def fake_enum_windows(callback, extra):
            for hwnd in windows:
                callback(hwnd, extra)

        win32gui.EnumWindows = fake_enum_windows

        win32process = types.ModuleType("win32process")
        win32process.GetWindowThreadProcessId = lambda hwnd: (1, windows[hwnd]["pid"])

        stubs = {
            "win32con": win32con,
            "win32gui": win32gui,
            "win32process": win32process,
        }
        with _load_module_with_stubs("platforms.windows.window_manager", stubs) as mod:
            wm = mod.WindowsWindowManager()
            result = wm.get_topmost_windows()

        self.assertEqual(
            result,
            [
                {"hwnd": 101, "title": "", "pid": other_pid},
                {"hwnd": 102, "title": "   ", "pid": other_pid},
                {"hwnd": 103, "title": "Notepad", "pid": other_pid},
                {"hwnd": 104, "title": "", "pid": other_pid},
            ],
        )

    def test_macos_get_topmost_windows_includes_untitled_and_keeps_filters(self):
        fake_windows = [
            {"kCGWindowLayer": 3, "kCGWindowOwnerPID": 1001, "kCGWindowName": "", "kCGWindowOwnerName": ""},
            {"kCGWindowLayer": 4, "kCGWindowOwnerPID": 1002, "kCGWindowName": None, "kCGWindowOwnerName": None},
            {"kCGWindowLayer": 5, "kCGWindowOwnerPID": 1003, "kCGWindowName": "Notes", "kCGWindowOwnerName": "Notes"},
            {"kCGWindowLayer": 5, "kCGWindowOwnerPID": 1003, "kCGWindowName": "Duplicate", "kCGWindowOwnerName": "Notes"},
            # 层级不在浮动窗口范围内，应被过滤
            {"kCGWindowLayer": 0, "kCGWindowOwnerPID": 2001, "kCGWindowName": "Normal", "kCGWindowOwnerName": "App"},
            {"kCGWindowLayer": 25, "kCGWindowOwnerPID": 2002, "kCGWindowName": "Overlay", "kCGWindowOwnerName": "Sys"},
        ]

        appkit = types.ModuleType("AppKit")
        ns_workspace = Mock()
        ns_workspace.sharedWorkspace.return_value = Mock()
        appkit.NSWorkspace = ns_workspace

        quartz = types.ModuleType("Quartz")
        quartz.kCGNullWindowID = 0
        quartz.kCGFloatingWindowLevelKey = 5
        quartz.kCGWindowListOptionOnScreenOnly = 1
        quartz.kCGWindowListExcludeDesktopElements = 16
        quartz.CGWindowLevelForKey = lambda _key: 3
        quartz.CGWindowListCopyWindowInfo = lambda _opts, _wid: fake_windows

        stubs = {"AppKit": appkit, "Quartz": quartz}
        with _load_module_with_stubs("platforms.macos.window_manager", stubs) as mod:
            wm = mod.MacOSWindowManager()
            result = wm.get_topmost_windows()

        self.assertEqual(
            result,
            [
                {"hwnd": 1001, "title": "", "pid": 1001},
                {"hwnd": 1002, "title": "", "pid": 1002},
                {"hwnd": 1003, "title": "Notes", "pid": 1003},
            ],
        )


class TestWindowsGetForegroundWindowFilterStubbed(unittest.TestCase):
    """使用 stub 跨平台验证 Windows get_foreground_window 的排除过滤与异常保守放行语义。"""

    WS_EX_TOPMOST = 0x0008
    WS_EX_TOOLWINDOW = 0x00000080
    WS_EX_APPWINDOW = 0x00040000
    GWL_EXSTYLE = -20

    def _run_foreground(
        self,
        *,
        hwnd: int,
        title: str = "",
        ex_style: int = 0,
        pid: int | None = None,
        cls: str = "NormalApp",
        class_error: Exception | None = None,
        pid_error: Exception | None = None,
        style_error: Exception | None = None,
    ):
        other_pid = os.getpid() + 1000 if pid is None else pid

        win32con = types.ModuleType("win32con")
        win32con.SWP_NOMOVE = 0x0002
        win32con.SWP_NOSIZE = 0x0001
        win32con.SWP_NOACTIVATE = 0x0010
        win32con.WS_EX_TOPMOST = self.WS_EX_TOPMOST
        win32con.GWL_EXSTYLE = self.GWL_EXSTYLE
        win32con.WS_EX_TOOLWINDOW = self.WS_EX_TOOLWINDOW
        win32con.WS_EX_APPWINDOW = self.WS_EX_APPWINDOW

        win32gui = types.ModuleType("win32gui")
        win32gui.GetForegroundWindow = lambda: hwnd
        win32gui.GetWindowText = lambda _h: title

        def fake_get_window_long(_h, idx):
            if style_error is not None:
                raise style_error
            return ex_style if idx == self.GWL_EXSTYLE else 0

        def fake_get_class_name(_h):
            if class_error is not None:
                raise class_error
            return cls

        win32gui.GetWindowLong = fake_get_window_long
        win32gui.GetClassName = fake_get_class_name

        win32process = types.ModuleType("win32process")

        def fake_get_pid(_h):
            if pid_error is not None:
                raise pid_error
            return (1, other_pid)

        win32process.GetWindowThreadProcessId = fake_get_pid

        stubs = {
            "win32con": win32con,
            "win32gui": win32gui,
            "win32process": win32process,
        }
        with _load_module_with_stubs("platforms.windows.window_manager", stubs) as mod:
            wm = mod.WindowsWindowManager()
            return wm.get_foreground_window()

    def test_excludes_system_self_and_pure_tool_windows(self):
        cases = [
            (
                "taskbar",
                {
                    "hwnd": 301,
                    "title": "",
                    "ex_style": self.WS_EX_TOPMOST,
                    "cls": "Shell_TrayWnd",
                },
                "Shell_TrayWnd",
            ),
            (
                "progman",
                {"hwnd": 302, "title": "Program Manager", "ex_style": 0, "cls": "Progman"},
                "Progman",
            ),
            (
                "workerw",
                {"hwnd": 303, "title": "", "ex_style": 0, "cls": "WorkerW"},
                "WorkerW",
            ),
            (
                "self_process",
                {"hwnd": 304, "title": "TopMost Tool", "ex_style": 0, "pid": os.getpid(), "cls": "TkTopLevel"},
                "本进程窗口",
            ),
            (
                "pure_tool_window",
                {"hwnd": 305, "title": "FloatingTool", "ex_style": self.WS_EX_TOOLWINDOW, "cls": "ToolOnly"},
                "WS_EX_TOOLWINDOW",
            ),
        ]

        for name, kwargs, expected_reason in cases:
            with self.subTest(case=name):
                with self.assertLogs("platforms.windows.window_manager", level="WARNING") as cm:
                    result = self._run_foreground(**kwargs)
                self.assertEqual(result, (0, ""))
                self.assertTrue(
                    any(expected_reason in msg for msg in cm.output),
                    f"Expected {expected_reason!r} in warning logs: {cm.output}",
                )

    def test_allows_normal_untitled_and_appwindow_tool_windows(self):
        self.assertEqual(
            self._run_foreground(hwnd=401, title="Notepad", ex_style=0, cls="Notepad"),
            (401, "Notepad"),
        )
        self.assertEqual(
            self._run_foreground(hwnd=402, title="", ex_style=0, cls="CustomWnd"),
            (402, ""),
        )
        self.assertEqual(
            self._run_foreground(
                hwnd=403,
                title="AppTool",
                ex_style=self.WS_EX_TOOLWINDOW | self.WS_EX_APPWINDOW,
                cls="AppToolWnd",
            ),
            (403, "AppTool"),
        )

    def test_allows_foreground_when_get_class_name_raises(self):
        with self.assertLogs("platforms.windows.window_manager", level="WARNING") as cm:
            result = self._run_foreground(
                hwnd=501,
                title="Normal App",
                ex_style=0,
                class_error=RuntimeError("GetClassName failed"),
            )
        self.assertEqual(result, (501, "Normal App"))
        self.assertTrue(any("类名" in msg for msg in cm.output))

    def test_allows_foreground_when_pid_or_style_query_raises(self):
        with self.assertLogs("platforms.windows.window_manager", level="WARNING"):
            self.assertEqual(
                self._run_foreground(
                    hwnd=502,
                    title="PidErr App",
                    pid_error=RuntimeError("GetWindowThreadProcessId failed"),
                ),
                (502, "PidErr App"),
            )
        with self.assertLogs("platforms.windows.window_manager", level="WARNING"):
            self.assertEqual(
                self._run_foreground(
                    hwnd=503,
                    title="StyleErr App",
                    style_error=RuntimeError("GetWindowLong failed"),
                ),
                (503, "StyleErr App"),
            )

    def test_still_excludes_self_process_when_get_class_name_raises(self):
        with self.assertLogs("platforms.windows.window_manager", level="WARNING") as cm:
            result = self._run_foreground(
                hwnd=504,
                title="Self Dialog",
                pid=os.getpid(),
                class_error=RuntimeError("GetClassName failed"),
            )
        self.assertEqual(result, (0, ""))
        self.assertTrue(any("本进程窗口" in msg for msg in cm.output))


if __name__ == "__main__":
    unittest.main()
