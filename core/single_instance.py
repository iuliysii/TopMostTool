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
_ERROR_ALREADY_EXISTS = 183

_mutex_handle = None
_lock_fd = None
_LOCK_FILE = None


def _posix_lock_path() -> str:
    """每用户锁文件。共享 /tmp 固定路径会让其他用户的实例互相挡住。"""
    try:
        from config.config_manager import user_config_dir

        lock_dir = user_config_dir()
        os.makedirs(lock_dir, exist_ok=True)
        return os.path.join(lock_dir, "topmost-tool.lock")
    except Exception:
        uid = os.getuid() if hasattr(os, "getuid") else 0
        return os.path.join(tempfile.gettempdir(), f"topmost-tool-{uid}.lock")


def acquire() -> bool:
    """尝试获取单实例锁。True=本进程是唯一实例，False=已有实例在跑。"""
    global _mutex_handle, _lock_fd, _LOCK_FILE
    if sys.platform == "win32":
        try:
            import ctypes

            # windll.kernel32 不保存 LastError，且默认 restype 是 32 位 int，
            # 64 位句柄会被截断，GetLastError 也经常读到被 ctypes 覆盖后的值。
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.CreateMutexW.restype = ctypes.c_void_p
            kernel32.CreateMutexW.argtypes = (
                ctypes.c_void_p,
                ctypes.c_bool,
                ctypes.c_wchar_p,
            )
            kernel32.CloseHandle.argtypes = (ctypes.c_void_p,)
            kernel32.CloseHandle.restype = ctypes.c_bool

            ctypes.set_last_error(0)
            handle = kernel32.CreateMutexW(None, False, _MUTEX_NAME)
            last_error = ctypes.get_last_error()
            if not handle:
                log.warning("CreateMutexW 失败，跳过单实例检查")
                return True
            if last_error == _ERROR_ALREADY_EXISTS:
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

            _LOCK_FILE = _posix_lock_path()
            fd = os.open(_LOCK_FILE, os.O_CREAT | os.O_RDWR, 0o600)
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

            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.CloseHandle.argtypes = (ctypes.c_void_p,)
            kernel32.CloseHandle.restype = ctypes.c_bool
            kernel32.CloseHandle(_mutex_handle)
        except Exception:
            pass
        _mutex_handle = None
    if _lock_fd is not None:
        try:
            os.close(_lock_fd)
        except Exception:
            pass
        _lock_fd = None
