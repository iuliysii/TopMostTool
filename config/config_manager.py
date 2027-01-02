"""
config_manager.py  —  配置管理模块
支持配置验证、批量更新、热重载、类型安全
"""

import errno
import inspect
import json
import logging
import os
import shutil
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, asdict, field
from typing import Any, Optional, Callable, List, ClassVar

if sys.platform == "win32":
    import winreg

log = logging.getLogger(__name__)



# 系统/常用软件保留组合，注册成全局置顶键会劫持正常操作，一律拒绝
RESERVED_HOTKEYS = frozenset({
    "alt+f4", "alt+tab", "alt+esc", "alt+space",
    "ctrl+c", "ctrl+v", "ctrl+x", "ctrl+z", "ctrl+y", "ctrl+a",
    "ctrl+s", "ctrl+f", "ctrl+p", "ctrl+n", "ctrl+o", "ctrl+w",
    "ctrl+t", "ctrl+r", "ctrl+q", "ctrl+alt+delete", "ctrl+alt+del",
    "ctrl+shift+esc", "ctrl+shift+escape", "win+l", "win+d",
    "win+e", "win+r", "win+tab",
    "win+space",  # Windows 切输入法 / macOS Spotlight / GNOME 切输入源
    "cmd+q", "cmd+c", "cmd+v",
    "cmd+x", "cmd+z", "cmd+a", "cmd+s", "cmd+tab",
})
# alt+space 是 VALID_HOTKEYS 里的历史预设，但它是 Windows 系统菜单键，
# 从保留表移除以免自相矛盾——实际仍不推荐，见 README 说明。
RESERVED_HOTKEYS = RESERVED_HOTKEYS - {"alt+space"}

_MODIFIERS = frozenset({"ctrl", "alt", "shift", "win", "cmd", "super"})
_STRONG_MODIFIERS = frozenset({"ctrl", "alt", "win", "cmd", "super"})
_MODIFIER_ALIASES = {"win": "meta", "cmd": "meta", "super": "meta"}
_MAIN_KEY_ALIASES = {"escape": "esc"}


def _canonical_hotkey(hotkey: str) -> str:
    """保留表条目归一成与 validate_hotkey 候选相同的规范形。"""
    parts = [p.strip() for p in hotkey.lower().split("+") if p.strip()]
    mods = [_MODIFIER_ALIASES.get(p, p) for p in parts if p in _MODIFIERS]
    mains = [_MAIN_KEY_ALIASES.get(p, p) for p in parts if p not in _MODIFIERS]
    order = ["ctrl", "alt", "shift", "meta"]
    return "+".join(sorted(mods, key=order.index) + mains)


_MAIN_KEYS = frozenset(
    {"space", "tab", "enter", "esc", "escape", "home", "end",
     "pageup", "pagedown", "insert", "delete", "backspace"}
    | {f"f{i}" for i in range(1, 13)}
    | {chr(c) for c in range(ord("a"), ord("z") + 1)}
    | {str(i) for i in range(10)}
)


_RESERVED_CANONICAL = frozenset(_canonical_hotkey(h) for h in RESERVED_HOTKEYS)


def validate_hotkey(hotkey) -> bool:
    """快捷键合法性校验（配置与对话框共用）。

    规则：字符串；按 '+' 拆分后不能含空段；至少一个强修饰键（ctrl/alt/win/cmd/super，
    shift 单独不算——shift+字母就是打字）；恰好一个主键；
    修饰键不重复；不在系统保留组合表内。
    """
    if not isinstance(hotkey, str):
        return False
    parts = [p.strip() for p in hotkey.lower().split("+")]
    if any(not p for p in parts):
        return False
    if len(parts) < 2 or len(parts) != len(set(parts)):
        return False
    modifiers = [p for p in parts if p in _MODIFIERS]
    main_keys = [p for p in parts if p not in _MODIFIERS]
    if len(main_keys) != 1 or main_keys[0] not in _MAIN_KEYS:
        return False
    if not any(m in _STRONG_MODIFIERS for m in modifiers):
        return False
    # 别名归一后查保留表：win/cmd/super 是同一物理修饰键在不同平台的叫法
    # （对话框在 Linux/macOS 录制得到 super），escape 与 esc 同键。
    # 不归一的话 super+l（锁屏）、alt+escape（切窗口）等保留组合换个拼写就绕过。
    # 保留表本身也按同一规则归一（见 _RESERVED_CANONICAL），避免把 cmd+q
    # 映射成表里没有的 win+q 反而放行。
    canon_mods = [_MODIFIER_ALIASES.get(m, m) for m in modifiers]
    if len(canon_mods) != len(set(canon_mods)):
        return False  # win+super+l 这类同键别名叠加
    order = ["ctrl", "alt", "shift", "meta"]
    canonical = "+".join(
        sorted(canon_mods, key=order.index)
        + [_MAIN_KEY_ALIASES.get(main_keys[0], main_keys[0])]
    )
    return canonical not in _RESERVED_CANONICAL


@dataclass
class AppConfig:
    """应用配置数据类，提供类型安全的配置访问"""
    hotkey: str = "ctrl+space"
    autostart: bool = False
    notify_on_topmost: bool = True
    language: str = "zh_CN"
    version: str = "1.2.27"
    
    VALID_HOTKEYS: ClassVar[tuple] = (
        "ctrl+space", "ctrl+f1", "ctrl+f2", "ctrl+f3", "ctrl+f4",
        "ctrl+f5", "ctrl+f6", "ctrl+f7", "ctrl+f8", "ctrl+f9",
        "ctrl+f10", "ctrl+f11", "ctrl+f12", "alt+space", "alt+f1",
        "win+t", "ctrl+alt+t", "ctrl+shift+t"
    )
    
    VALID_LANGUAGES: ClassVar[tuple] = ("zh_CN", "en")
    
    def __post_init__(self):
        self.hotkey = self._normalize_hotkey(self.hotkey)
        self._validate()
    
    def _normalize_hotkey(self, hotkey) -> str:
        """规范化快捷键格式"""
        if not isinstance(hotkey, str) or not hotkey.strip():
            return "ctrl+space"
        return hotkey.lower().strip()
    
    def _validate(self) -> None:
        """验证配置值"""
        if not self.is_valid_hotkey():
            log.warning(f"Invalid hotkey '{self.hotkey}', using default")
            self.hotkey = "ctrl+space"
        
        if self.language not in self.VALID_LANGUAGES:
            log.warning(f"Invalid language '{self.language}', using default")
            self.language = "zh_CN"
    
    def is_valid_hotkey(self) -> bool:
        """检查快捷键是否有效"""
        return validate_hotkey(self.hotkey)

    def validate_and_fix(self) -> List[str]:
        """验证并修复配置，返回警告列表"""
        warnings = []
        
        if not self.is_valid_hotkey():
            warnings.append(f"Invalid hotkey '{self.hotkey}', reset to default")
            self.hotkey = "ctrl+space"
        
        if self.language not in self.VALID_LANGUAGES:
            warnings.append(f"Invalid language '{self.language}', reset to default")
            self.language = "zh_CN"
        
        return warnings
    
    def to_dict(self) -> dict:
        """转换为字典"""
        data = {k: v for k, v in asdict(self).items() if not k.startswith('_')}
        data["version"] = type(self).version
        return data
    
    @classmethod
    def writable_fields(cls) -> frozenset[str]:
        """可写配置字段白名单（__init__ 参数去掉只读的 version，排除 ClassVar 与方法）。"""
        return frozenset(inspect.signature(cls).parameters) - {"version"}

    @classmethod
    def from_dict(cls, data: dict) -> 'AppConfig':
        """从字典创建配置，忽略未知字段"""
        if not isinstance(data, dict):
            return cls()
        
        # 只接受 __init__ 的参数名。__dataclass_fields__ 在 Python 3.12
        # 仍包含 ClassVar 常量，直接用它过滤会把旧 config.json 里残留的
        # VALID_HOTKEYS/VALID_LANGUAGES 传进 __init__ 导致 TypeError，
        # 整个配置被静默丢回默认值。
        # 同时丢弃文件里的旧 version，升级后始终使用当前版本。
        valid_keys = cls.writable_fields()
        filtered = {k: v for k, v in data.items() if k in valid_keys}
        # 坏类型直接丢弃回默认值，避免 int/list 等污染后续逻辑崩溃
        defaults = cls()
        for key, value in list(filtered.items()):
            expected = type(getattr(defaults, key))
            if expected is bool:
                if not isinstance(value, bool):
                    log.warning(f"Config {key} type {type(value).__name__} invalid, using default")
                    del filtered[key]
            elif not isinstance(value, expected):
                log.warning(f"Config {key} type {type(value).__name__} invalid, using default")
                del filtered[key]
        
        try:
            return cls(**filtered)
        except TypeError as e:
            log.warning(f"Config creation error: {e}")
            return cls()


_config_cache: Optional[AppConfig] = None
_change_callbacks: list[Callable[[AppConfig], None]] = []
_config_io_lock = threading.RLock()


def user_config_dir() -> str:
    """每用户可写配置目录。打包版把 config.json 与日志放在这里。"""
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
        return os.path.join(base, "TopMostTool")
    xdg = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(xdg, "topmost-tool")


def _legacy_frozen_config_path() -> str:
    return os.path.join(os.path.dirname(os.path.abspath(sys.executable)), "config.json")


def _migrate_legacy_frozen_config(new_path: str) -> None:
    """若新路径尚无配置且 exe 旁仍有旧 config.json，尽力复制过去。"""
    if os.path.exists(new_path):
        return
    old_path = _legacy_frozen_config_path()
    if not os.path.isfile(old_path):
        return
    try:
        parent = os.path.dirname(new_path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        shutil.copy2(old_path, new_path)
        log.info(f"Migrated config from {old_path} to {new_path}")
    except Exception as e:
        log.warning(f"Failed to migrate legacy config from {old_path}: {e}")


def _config_path(path: Optional[str] = None) -> str:
    """获取配置文件路径。传入 path 时原样使用，便于测试指定位置。"""
    if path:
        return path
    if getattr(sys, 'frozen', False):
        frozen_path = os.path.join(user_config_dir(), "config.json")
        _migrate_legacy_frozen_config(frozen_path)
        return frozen_path
    base_dir = os.path.dirname(os.path.abspath(__file__))
    parent = os.path.dirname(base_dir)
    parent_config = os.path.join(parent, "config.json")
    if os.path.exists(parent_config):
        return parent_config
    local_config = os.path.join(base_dir, "config.json")
    if os.path.exists(local_config):
        return local_config
    return os.path.join(user_config_dir(), "config.json")


_WINDOWS_TRANSIENT_WINERRORS = frozenset({5, 32})  # ACCESS_DENIED, SHARING_VIOLATION
_IO_RETRY_ATTEMPTS = 9
_IO_RETRY_BASE_DELAY = 0.01
_IO_RETRY_MAX_DELAY = 0.08


def _is_transient_windows_sharing_error(exc: BaseException) -> bool:
    """Windows 上并发 replace/read 可能短暂 Access denied / sharing violation。"""
    if not isinstance(exc, PermissionError):
        return False
    winerror = getattr(exc, "winerror", None)
    if winerror in _WINDOWS_TRANSIENT_WINERRORS:
        return True
    return sys.platform == "win32" and getattr(exc, "errno", None) == errno.EACCES


def _retry_transient_windows_io(operation):
    """对 Windows 瞬时共享错误做短退避重试；耗尽后原样抛出。"""
    delay = _IO_RETRY_BASE_DELAY
    for attempt in range(_IO_RETRY_ATTEMPTS):
        try:
            return operation()
        except PermissionError as exc:
            if (
                not _is_transient_windows_sharing_error(exc)
                or attempt == _IO_RETRY_ATTEMPTS - 1
            ):
                raise
            time.sleep(delay)
            delay = min(delay * 2, _IO_RETRY_MAX_DELAY)


def _read_json_file(path: str):
    """读取配置 JSON。utf-8-sig 兼容带 BOM 的手工编辑文件。"""
    def _read():
        with open(path, 'r', encoding='utf-8-sig') as f:
            return json.load(f)

    return _retry_transient_windows_io(_read)


def _writable_config_path(path: str) -> str:
    """若配置文件是符号链接，写入真实目标，避免 replace 把链接换成普通文件。"""
    if os.path.islink(path):
        return os.path.realpath(path)
    return path


def load() -> AppConfig:
    """加载配置，返回 AppConfig 实例"""
    global _config_cache

    with _config_io_lock:
        path = _config_path()
        file_data = {}

        if os.path.exists(path):
            try:
                file_data = _read_json_file(path)
                log.debug(f"Config loaded from: {path}")
            except json.JSONDecodeError as e:
                log.warning(f"Invalid JSON in config file: {e}")
            except Exception as e:
                log.warning(f"Failed to read config file: {e}")

        _config_cache = AppConfig.from_dict(file_data)
        warnings = _config_cache.validate_and_fix()

        for warning in warnings:
            log.warning(warning)

        return _config_cache


def save(config: Optional[AppConfig] = None) -> bool:
    """保存配置到文件（原子写入），返回是否真正落盘。

    失败只记日志不够：调用方（设置界面）据此区分已保存与保存失败，
    不能再把写不进去报成已保存。
    """
    global _config_cache

    with _config_io_lock:
        if config is not None:
            _config_cache = config

        if _config_cache is None:
            return False

        path = _writable_config_path(_config_path())
        parent_dir = os.path.dirname(path)

        if parent_dir and not os.path.exists(parent_dir):
            try:
                os.makedirs(parent_dir, exist_ok=True)
            except Exception as e:
                log.error(f"Failed to create config directory: {e}")
                return False

        temp_path = None
        try:
            fd, temp_path = tempfile.mkstemp(
                prefix=".config.",
                suffix=".tmp",
                dir=parent_dir or ".",
            )
            with os.fdopen(fd, 'w', encoding='utf-8') as f:
                json.dump(_config_cache.to_dict(), f, indent=2, ensure_ascii=False)

            _retry_transient_windows_io(lambda: os.replace(temp_path, path))
            temp_path = None

            log.debug(f"Config saved to: {path}")
            return True
        except Exception as e:
            log.error(f"Failed to save config: {e}")
            if temp_path and os.path.exists(temp_path):
                try:
                    os.remove(temp_path)
                except Exception:
                    pass
            return False


def get() -> AppConfig:
    """获取当前配置实例"""
    global _config_cache
    if _config_cache is None:
        _config_cache = load()
    return _config_cache


def _read_disk_config() -> Optional[AppConfig]:
    """从磁盘读取最新配置用于更新前合并；缺失、损坏或读取失败时返回 None。"""
    path = _config_path()
    if not os.path.exists(path):
        return None
    try:
        file_data = _read_json_file(path)
    except json.JSONDecodeError as e:
        log.warning(f"Invalid JSON in config file: {e}")
        return None
    except Exception as e:
        log.warning(f"Failed to read config file: {e}")
        return None

    if not isinstance(file_data, dict):
        log.warning("Invalid config file root: expected JSON object")
        return None

    disk_config = AppConfig.from_dict(file_data)
    disk_config.validate_and_fix()
    return disk_config


def update(**kwargs) -> bool:
    """批量更新配置项，返回是否成功（无变更也算成功；被拒或落盘失败返回 False）。

    更新前先从磁盘合并最新配置，避免多进程陈旧缓存整表覆盖其他进程已落盘的改动；
    落盘失败时回滚到合并后的更新前状态且不通知回调，避免运行期用着重启就丢的配置。
    """
    with _config_io_lock:
        return _update_locked(**kwargs)


def _update_locked(**kwargs) -> bool:
    config = get()
    writable_keys = AppConfig.writable_fields()
    disk_config = _read_disk_config()
    if disk_config is not None:
        for field_name in writable_keys:
            setattr(config, field_name, getattr(disk_config, field_name))

    changed = False
    rejected = False
    previous = {}
    
    for key, value in kwargs.items():
        if key not in writable_keys:
            log.warning(f"Config update rejected: non-writable or unknown key {key!r}")
            rejected = True
            continue
        
        # 类型与取值校验：坏值拒绝写入，不静默污染配置
        expected = type(getattr(config, key))
        if expected is bool:
            if not isinstance(value, bool):
                log.warning(f"Config update rejected: {key} must be bool")
                rejected = True
                continue
        elif not isinstance(value, expected):
            log.warning(f"Config update rejected: {key} must be {expected.__name__}")
            rejected = True
            continue
        if key == "hotkey" and not validate_hotkey(value):
            log.warning(f"Config update rejected: invalid hotkey {value!r}")
            rejected = True
            continue
        if key == "language" and value not in AppConfig.VALID_LANGUAGES:
            log.warning(f"Config update rejected: invalid language {value!r}")
            rejected = True
            continue
        old_value = getattr(config, key)
        if old_value != value:
            try:
                previous.setdefault(key, old_value)
                setattr(config, key, value)
                changed = True
                log.info(f"Config updated: {key} = {value}")
            except Exception as e:
                log.error(f"Failed to set {key}: {e}")
                rejected = True

    if changed:
        if not save(config):
            for key, old_value in previous.items():
                setattr(config, key, old_value)
            return False
        _notify_change(config)

    return not rejected


def on_change(callback: Callable[[AppConfig], None]) -> None:
    """注册配置变化回调"""
    if callback not in _change_callbacks:
        _change_callbacks.append(callback)


def _notify_change(config: AppConfig) -> None:
    """通知配置变化"""
    for callback in _change_callbacks[:]:
        try:
            callback(config)
        except Exception as e:
            log.error(f"Config callback error: {e}")


def _autostart_command() -> str:
    """当前安装对应的开机自启命令，需与注册表 Run 值完全一致。"""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    main_script = os.path.join(project_root, "main.py")
    return f'"{sys.executable}" "{main_script}"'


def _read_autostart_command() -> Optional[str]:
    """读取已登记的开机自启命令；未启用或读取失败时返回 None。"""
    if sys.platform != "win32":
        return None
    reg_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
    key_name = "TopMostTool"
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, reg_path, 0, winreg.KEY_READ)
        value, _ = winreg.QueryValueEx(key, key_name)
        winreg.CloseKey(key)
        return value if isinstance(value, str) else None
    except FileNotFoundError:
        return None
    except Exception:
        return None


def set_autostart(enable: bool) -> None:
    """设置或取消开机自启 (Windows only)"""
    if sys.platform != 'win32':
        log.warning("Autostart is only supported on Windows")
        return
    
    reg_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
    key_name = "TopMostTool"
    app_path = _autostart_command()
    
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, reg_path, 0, winreg.KEY_ALL_ACCESS)
        if enable:
            winreg.SetValueEx(key, key_name, 0, winreg.REG_SZ, app_path)
            log.info("Autostart enabled")
        else:
            try:
                winreg.DeleteValue(key, key_name)
                log.info("Autostart disabled")
            except FileNotFoundError:
                pass
        winreg.CloseKey(key)
        
        update(autostart=enable)
    except PermissionError:
        raise PermissionError("Permission denied: cannot modify registry")
    except Exception as e:
        log.error(f"Failed to set autostart: {e}")
        raise


def refresh_autostart_if_enabled() -> None:
    """若开机自启已打开，把注册表命令刷新为当前可执行文件路径。

    用户移动或替换 exe 后，旧 Run 值仍指向失效路径，下次开机不会启动。
    """
    if sys.platform != "win32":
        return
    current = _read_autostart_command()
    if not current:
        return
    if current == _autostart_command():
        return
    try:
        set_autostart(True)
    except Exception as e:
        log.warning(f"Failed to refresh autostart path: {e}")


def get_autostart() -> bool:
    """检查当前自启状态 (Windows only)"""
    if sys.platform != 'win32':
        return False
    
    reg_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
    key_name = "TopMostTool"
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, reg_path, 0, winreg.KEY_READ)
        winreg.QueryValueEx(key, key_name)
        winreg.CloseKey(key)
        return True
    except FileNotFoundError:
        return False
    except Exception:
        return False


if __name__ == "__main__":
    logging.basicConfig(level=logging.DEBUG)
    
    print("=== Config Manager Test ===")
    config = load()
    print(f"Config: {config.to_dict()}")
    print(f"Valid hotkey: {config.is_valid_hotkey()}")
    print(f"Autostart: {get_autostart()}")
    print(f"Config path: {_config_path()}")
    print("=== Test Complete ===")
