"""
logger.py  —  统一日志配置模块
提供全局日志实例，避免各模块重复配置
"""

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

_CONFIGURED = False
_LOG_FORMAT = "%(asctime)s [%(name)s] %(levelname)s %(message)s"
_DATE_FORMAT = "%H:%M:%S"
_ROTATE_MAX_BYTES = 1_000_000
_ROTATE_BACKUP_COUNT = 3


def _frozen_log_file() -> str | None:
    """打包且无控制台时，把日志写到每用户配置目录下的 logs/。"""
    try:
        from config.config_manager import user_config_dir

        log_dir = Path(user_config_dir()) / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        return str(log_dir / "topmost-tool.log")
    except Exception:
        return None


def setup_logging(level: int = logging.INFO, log_file: str | None = None) -> None:
    """
    配置全局日志格式

    Args:
        level: 日志级别，默认 INFO
        log_file: 可选的日志文件路径
    """
    global _CONFIGURED
    if _CONFIGURED:
        return

    handlers: list[logging.Handler] = []
    stream = sys.stdout if sys.stdout is not None else sys.stderr
    if stream is not None:
        handlers.append(logging.StreamHandler(stream))

    target_file = log_file
    frozen_default = False
    if target_file is None and getattr(sys, "frozen", False):
        target_file = _frozen_log_file()
        frozen_default = target_file is not None

    if target_file:
        try:
            log_path = Path(target_file)
            log_path.parent.mkdir(parents=True, exist_ok=True)
            if frozen_default:
                handlers.append(
                    RotatingFileHandler(
                        target_file,
                        maxBytes=_ROTATE_MAX_BYTES,
                        backupCount=_ROTATE_BACKUP_COUNT,
                        encoding="utf-8",
                    )
                )
            else:
                handlers.append(logging.FileHandler(target_file, encoding="utf-8"))
        except Exception:
            pass

    if not handlers:
        handlers.append(logging.NullHandler())

    logging.basicConfig(
        level=level,
        format=_LOG_FORMAT,
        datefmt=_DATE_FORMAT,
        handlers=handlers,
    )
    _CONFIGURED = True


def get_logger(name: str) -> logging.Logger:
    """获取指定名称的日志实例"""
    return logging.getLogger(name)
