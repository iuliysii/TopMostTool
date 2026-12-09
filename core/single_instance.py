"""
single_instance.py — 单实例锁
防止双开导致两个实例的全局快捷键互相抵消（toggle 两次等于没按）。
Windows 用命名互斥体，POSIX 用 flock 锁文件。
"""

import logging
import os
import sys
import tempfile

log = logging.getLogger(__name__)

_MUTEX_NAME = "TopMostTool_SingleInstance_Mutex"
_LOCK_FILE = os.path.join(tempfile.gettempdir(), "topmost-tool.lock")

_mutex_handle = None
_lock_fd = None


def acquire() -> bool:
    """尝试获取单实例锁。True=本进程是唯一实例，False=已有实例在跑。"""
    global _mutex_handle, _lock_fd
    if sys.platform == "win32":
        try:
            import ctypes

            kernel32 = ctypes.windll.kernel32
            handle = kernel32.CreateMutexW(None, False, _MUTEX_NAME)
            if not handle:
                log.warning("CreateMutexW 失败，跳过单实例检查")
                return True
            if kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
                kernel32.CloseHandle(handle)
                return False
            _mutex_handle = handle
            return True
        except Exception as e:
            log.warning(f"单实例互斥体创建异常，跳过检查: {e}")
            return True
    else:
        try:
            import fcntl

            fd = os.open(_LOCK_FILE, os.O_CREAT | os.O_RDWR, 0o644)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                os.close(fd)
                return False
            _lock_fd = fd
            return True
        except Exception as e:
            log.warning(f"单实例锁文件异常，跳过检查: {e}")
            return True


def release() -> None:
    """释放单实例锁（进程退出时操作系统也会自动释放）。"""
    global _mutex_handle, _lock_fd
    if _mutex_handle is not None:
        try:
            import ctypes

            ctypes.windll.kernel32.CloseHandle(_mutex_handle)
        except Exception:
            pass
        _mutex_handle = None
    if _lock_fd is not None:
        try:
            os.close(_lock_fd)
        except Exception:
            pass
        _lock_fd = None
