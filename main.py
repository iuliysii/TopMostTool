"""
main.py  —  应用入口
整合所有模块，启动托盘主循环。支持多语言、跨平台
"""

import logging
import os
import sys
import threading
import time

from core.logger import setup_logging, get_logger
from core.app_state import get_state
from core.i18n import init as init_i18n, t, get_language

setup_logging()
log = get_logger("main")

# 必须在导入托盘模块之前就绪：pystray 在 Linux 上导入时就会连 X11，
# 失败会走 _startup_failure → _cleanup_runtime。
_window_manager = None
_hotkey_listener = None
_quit_done = False
_toggle_lock = threading.Lock()
_last_toggle_at = 0.0
_DEBOUNCE_SECONDS = 0.3


def _linux_env(name: str) -> str:
    return (os.environ.get(name) or "").strip()


def _display_available() -> bool:
    """无显示环境时不要尝试弹 GUI 对话框。Linux 上 Tk/X11 需要 DISPLAY。"""
    if sys.platform.startswith("linux"):
        return bool(_linux_env("DISPLAY"))
    return True


def _linux_missing_x11_message() -> str | None:
    """纯 Wayland 或未设置 DISPLAY 时返回可读原因；XWayland（有 DISPLAY）返回 None。"""
    if not sys.platform.startswith("linux"):
        return None
    if _linux_env("DISPLAY"):
        return None
    try:
        init_i18n()
        if _linux_env("WAYLAND_DISPLAY"):
            message = t("notifications.wayland_requires_x11")
            if message != "notifications.wayland_requires_x11":
                return message
        else:
            message = t("notifications.display_required")
            if message != "notifications.display_required":
                return message
    except Exception:
        pass
    if _linux_env("WAYLAND_DISPLAY"):
        return (
            "当前是纯 Wayland 会话（已设置 WAYLAND_DISPLAY，但 DISPLAY 为空）。"
            "TopMost Tool 需要 X11/XWayland，无法在纯 Wayland 下运行。"
            "请启用 XWayland，或在 X11 会话中启动。"
            " / Pure Wayland session detected (WAYLAND_DISPLAY is set but DISPLAY is empty). "
            "TopMost Tool requires X11/XWayland. Enable XWayland or start the app in an X11 session."
        )
    return (
        "未设置 DISPLAY，TopMost Tool 需要 X11 显示环境。"
        " / DISPLAY is not set; TopMost Tool requires an X11 display."
    )


def _cleanup_runtime() -> None:
    """启动失败或退出时释放快捷键钩子和窗口管理器连接。可重复调用。"""
    global _hotkey_listener, _window_manager
    if _hotkey_listener:
        try:
            _hotkey_listener.stop()
        except Exception as e:
            log.error(f"停止快捷键监听失败: {e}")
        _hotkey_listener = None
    if _window_manager and hasattr(_window_manager, "close"):
        try:
            _window_manager.close()
        except Exception as e:
            log.error(f"关闭窗口管理器失败: {e}")


def _startup_failure(exc: BaseException, *, missing_deps: bool = False) -> None:
    """启动失败时记日志、打印可读信息，有显示时再尽力弹窗，避免 PyInstaller 裸 traceback。"""
    _cleanup_runtime()
    log.error(f"启动失败: {exc}")
    if missing_deps:
        log.error("请确认已安装依赖：pip install -r requirements.txt")
    try:
        init_i18n()
        title = t("notifications.startup_failed")
        message = t("notifications.startup_failed_detail", error=str(exc))
        if title == "notifications.startup_failed":
            raise RuntimeError("i18n unavailable")
    except Exception:
        title = "TopMost Tool"
        message = f"启动失败 / Failed to start: {exc}"
    stream = sys.stderr if sys.stderr is not None else sys.stdout
    if stream is not None:
        print(message, file=stream)
    if _display_available():
        try:
            import tkinter as tk
            from tkinter import messagebox

            root = tk.Tk()
            root.withdraw()
            messagebox.showerror(title, message)
            root.destroy()
        except Exception:
            pass
    sys.exit(1)


_linux_x11_error = _linux_missing_x11_message()
if _linux_x11_error:
    _startup_failure(RuntimeError(_linux_x11_error))

try:
    from config import config_manager
    from ui.tray_app import TrayApp
except Exception as e:
    log.error(f"模块导入失败: {e}")
    _startup_failure(e, missing_deps=isinstance(e, ImportError))


def on_hotkey_triggered() -> None:
    """快捷键触发时的处理逻辑（带锁 + 防抖，长按/连按不反复翻转）"""
    global _last_toggle_at
    if _quit_done:
        return
    if not _toggle_lock.acquire(blocking=False):
        return
    try:
        if _quit_done:
            return
        now = time.monotonic()
        if now - _last_toggle_at < _DEBOUNCE_SECONDS:
            return
        _last_toggle_at = now
        _toggle_foreground()
    finally:
        _toggle_lock.release()


def _toggle_foreground() -> None:
    state = get_state()

    hwnd, title = _window_manager.get_foreground_window()
    
    if not hwnd:
        log.warning("on_hotkey_triggered: 未能获取焦点窗口，跳过")
        return
    
    try:
        new_state = _window_manager.toggle_topmost(hwnd)
    except PermissionError:
        log.warning(f"权限不足，无法操作窗口: {title!r}")
        if state.tray_ref:
            state.tray_ref.notify(t('notifications.permission_denied'), t('notifications.run_as_admin'), force=True)
        return
    except Exception as e:
        log.error(f"toggle_topmost 意外异常 hwnd={hwnd}: {e}")
        return
    
    if new_state is None:
        # 失败必须给用户反馈（macOS 不支持/WM 拒绝等），不能静默
        log.warning(f"置顶操作失败: {title!r}")
        if state.tray_ref:
            if not getattr(_window_manager, "supports_topmost", True):
                state.tray_ref.notify(t('notifications.unsupported'), t('notifications.unsupported_macos'), force=True)
            else:
                state.tray_ref.notify(t('notifications.pin_failed'), (title[:28] + '…') if len(title) > 28 else title, force=True)
        return

    short_title = (title[:28] + "…") if len(title) > 28 else title
    
    if new_state:
        state.add_hwnd(hwnd, _window_manager.get_window_pid(hwnd))
        log.info(t('log.pinned', hwnd=hwnd, title=title))
        if state.tray_ref:
            state.tray_ref.notify(t('notifications.pinned'), short_title)
    else:
        state.remove_hwnd(hwnd)
        log.info(t('log.unpinned', hwnd=hwnd, title=title))
        if state.tray_ref:
            state.tray_ref.notify(t('notifications.unpinned'), short_title)


def on_unpin_window(hwnd: int) -> None:
    """取消单个窗口置顶（由托盘菜单调用，只动自己置顶的窗口）"""
    state = get_state()
    managed = state.managed
    if hwnd not in managed:
        log.warning(f"on_unpin_window: hwnd={hwnd} 不是本工具置顶的窗口，拒绝操作")
        return
    pid = managed[hwnd]
    if not pid:
        try:
            refreshed = _window_manager.get_window_pid(hwnd)
        except Exception as e:
            log.warning(f"on_unpin_window: 补读 pid 失败 hwnd={hwnd}: {e}")
            refreshed = 0
        if refreshed:
            pid = refreshed
            state.add_hwnd(hwnd, pid)
    try:
        valid = _window_manager.is_window_valid(hwnd, pid)
    except Exception as e:
        log.warning(
            f"on_unpin_window: 校验窗口有效性异常，跳过操作并保留记录 (hwnd={hwnd}, pid={pid}): {e}"
        )
        return
    if not valid:
        state.remove_hwnd(hwnd)
        log.warning(
            f"on_unpin_window: 窗口已失效或句柄已被复用，仅移除记录不操作 (hwnd={hwnd}, pid={pid})"
        )
        return
    try:
        success = _window_manager.set_topmost(hwnd, False)
        if success:
            state.remove_hwnd(hwnd)
            log.info(t('log.unpinned', hwnd=hwnd, title=''))
            if state.tray_ref:
                state.tray_ref.notify(t('notifications.unpinned'), '')
        else:
            log.warning(f"on_unpin_window: set_topmost 返回失败 (hwnd={hwnd})")
            if state.tray_ref:
                state.tray_ref.notify(t('notifications.unpin_failed'), '', force=True)
    except PermissionError as e:
        log.warning(f"on_unpin_window: 权限不足无法取消置顶 (hwnd={hwnd}): {e}")
        if state.tray_ref:
            state.tray_ref.notify(t('notifications.permission_denied'), t('notifications.run_as_admin'), force=True)
    except Exception as e:
        log.error(f"on_unpin_window 失败 (hwnd={hwnd}): {e}")
        if state.tray_ref:
            state.tray_ref.notify(t('notifications.unpin_failed'), '', force=True)


def on_clear_all() -> None:
    """取消全部置顶窗口"""
    state = get_state()
    if _window_manager is not None:
        removed = state.prune(_window_manager.is_window_valid)
        if removed:
            log.info(f"on_clear_all: 已移除失效窗口句柄 {removed}")
    hwnds = state.get_hwnds()
    
    if not hwnds:
        log.info("on_clear_all: 当前无置顶窗口，跳过")
        return
    
    count = 0
    failed = 0
    for hwnd in hwnds:
        managed = state.managed
        if hwnd not in managed:
            continue
        pid = managed[hwnd]
        if not pid:
            try:
                refreshed = _window_manager.get_window_pid(hwnd)
            except Exception as e:
                log.warning(f"on_clear_all: 补读 pid 失败 hwnd={hwnd}: {e}")
                refreshed = 0
            if refreshed:
                pid = refreshed
                state.add_hwnd(hwnd, pid)
        try:
            valid = _window_manager.is_window_valid(hwnd, pid)
        except Exception as e:
            failed += 1
            log.warning(
                f"on_clear_all: 校验窗口有效性异常，跳过操作并保留记录 (hwnd={hwnd}, pid={pid}): {e}"
            )
            continue
        if valid is None:
            failed += 1
            log.warning(
                f"on_clear_all: 校验窗口有效性结果未知，跳过操作并保留记录 (hwnd={hwnd}, pid={pid})"
            )
            continue
        if not valid:
            state.remove_hwnd(hwnd)
            log.warning(
                f"on_clear_all: 窗口已失效或句柄已被复用，仅移除记录不操作 (hwnd={hwnd}, pid={pid})"
            )
            continue
        try:
            if _window_manager.set_topmost(hwnd, False):
                state.remove_hwnd(hwnd)
                count += 1
            else:
                failed += 1
                log.warning(f"on_clear_all: 取消置顶失败 (hwnd={hwnd})")
        except PermissionError as e:
            failed += 1
            log.warning(f"on_clear_all: 权限不足无法取消置顶 (hwnd={hwnd}): {e}")
        except Exception as e:
            failed += 1
            log.error(f"on_clear_all: 取消置顶异常 (hwnd={hwnd}): {e}")
    
    if count > 0:
        log.info(t('log.clear_all', count=count))
    if failed > 0:
        if state.tray_ref:
            state.tray_ref.notify(
                t('notifications.unpin_failed'),
                t('notifications.unpin_failed_count', count=failed),
                force=True,
            )
    elif count > 0:
        if state.tray_ref:
            state.tray_ref.notify(t('notifications.all_unpinned'), t('notifications.windows_restored'))


def on_quit() -> None:
    """退出前清理"""
    global _quit_done
    if _quit_done:
        return
    _quit_done = True
    log.info(t('log.exiting'))
    if _hotkey_listener:
        try:
            _hotkey_listener.stop()
        except Exception as e:
            log.error(f"停止快捷键监听失败: {e}")
    # 等正在执行的快捷键回调结束，避免退出清理后又把窗口重新置顶。
    toggle_locked = _toggle_lock.acquire(timeout=2.0)
    if not toggle_locked:
        log.warning("退出时等待快捷键回调超时，继续清理")
    try:
        try:
            on_clear_all()
        except Exception as e:
            log.error(f"退出清理置顶窗口失败: {e}")
        if _window_manager and hasattr(_window_manager, 'close'):
            try:
                _window_manager.close()
            except Exception as e:
                log.error(f"关闭窗口管理器失败: {e}")
        log.info(t('log.cleanup_done'))
    finally:
        if toggle_locked:
            _toggle_lock.release()


def on_hotkey_change(new_hotkey: str) -> None:
    """快捷键变化回调：监听更新成功才持久化，失败回滚并通知"""
    state = get_state()
    old_hotkey = _hotkey_listener.hotkey if _hotkey_listener else None
    if _hotkey_listener:
        try:
            _hotkey_listener.update_hotkey(new_hotkey)
        except Exception as e:
            log.error(f"更新快捷键失败 {new_hotkey!r}: {e}")
            # 配置文件可能已被设置子进程写成新键，回滚为监听器实际生效的旧键
            old = _hotkey_listener.hotkey
            rollback_failed = False
            if old and not config_manager.update(hotkey=old):
                rollback_failed = True
                log.error(f"回滚快捷键配置失败，未能恢复为: {old.upper()}")
            if state.tray_ref:
                msg = t('settings.save_failed') if rollback_failed else new_hotkey.upper()
                state.tray_ref.notify(t('notifications.hotkey_failed'), msg, force=True)
            return
    if not config_manager.update(hotkey=new_hotkey):
        log.error(f"快捷键配置保存失败: {new_hotkey.upper()}")
        if (
            _hotkey_listener
            and isinstance(old_hotkey, str)
            and old_hotkey
            and old_hotkey.lower().strip() != new_hotkey.lower().strip()
        ):
            try:
                _hotkey_listener.update_hotkey(old_hotkey)
            except Exception as e:
                log.error(f"保存失败后回滚快捷键监听失败 {old_hotkey!r}: {e}")
        if state.tray_ref:
            state.tray_ref.notify(t('settings.hotkey_section'), t('settings.save_failed'), force=True)
        return
    log.info(f"快捷键已更新为: {new_hotkey.upper()}")


def _notify_already_running() -> None:
    """第二实例退出前给出可见提示，避免 --noconsole 打包版看起来像没点开。"""
    log.warning("已有 TopMostTool 实例在运行，本次启动退出（防双实例快捷键互抵）")
    try:
        init_i18n()
        title = t("notifications.already_running")
        message = t("notifications.already_running_detail")
        if title == "notifications.already_running":
            raise RuntimeError("i18n unavailable")
    except Exception:
        title = "TopMost Tool"
        message = (
            "TopMost Tool 已在运行，请使用现有托盘图标。"
            " / TopMost Tool is already running. Use the existing tray icon."
        )
    stream = sys.stderr if sys.stderr is not None else sys.stdout
    if stream is not None:
        print(message, file=stream)
    if _display_available():
        try:
            import tkinter as tk
            from tkinter import messagebox

            root = tk.Tk()
            root.withdraw()
            messagebox.showinfo(title, message)
            root.destroy()
        except Exception:
            pass


def main() -> None:
    global _window_manager, _hotkey_listener

    # 打包版对话框子进程入口：frozen 时 sys.executable 是 exe 本身，
    # 用 --dialog 参数在进程内跑对话框逻辑（-m 在 frozen 下会被忽略）
    if len(sys.argv) > 1 and sys.argv[1] == "--dialog":
        from ui.dialog_runner import main as dialog_main
        sys.argv = [sys.argv[0]] + sys.argv[2:]
        dialog_main()
        return

    from core import single_instance
    if not single_instance.acquire():
        _notify_already_running()
        return

    try:
        from platforms import get_platform, get_window_manager, get_hotkey_listener
        log.info(f"检测到平台: {get_platform()}")
    except Exception as e:
        log.error(f"平台模块导入失败: {e}")
        _startup_failure(e, missing_deps=isinstance(e, ImportError))
    
    try:
        cfg = config_manager.load()
    except Exception as e:
        log.error(f"配置加载失败，使用默认值: {e}")
        cfg = config_manager.AppConfig()
    
    init_i18n(cfg.language)
    log.info(t('log.starting'))

    if sys.platform == "win32":
        try:
            config_manager.refresh_autostart_if_enabled()
        except Exception as e:
            log.warning(f"刷新开机自启路径失败: {e}")
    
    try:
        _window_manager = get_window_manager()
        _hotkey_listener = get_hotkey_listener()
    except Exception as e:
        log.error(f"平台初始化失败: {e}")
        _startup_failure(e, missing_deps=isinstance(e, ImportError))
    
    hotkey = cfg.hotkey
    log.info(t('log.config_loaded', hotkey=hotkey))
    
    try:
        _hotkey_listener.start(hotkey, on_hotkey_triggered)
        log.info(t('log.hotkey_started', hotkey=hotkey.upper()))
    except Exception as e:
        log.error(f"快捷键监听启动失败: {e}")
        _startup_failure(e)
    
    state = get_state()
    
    tray = TrayApp(
        on_clear_all=on_clear_all,
        on_unpin_window=on_unpin_window,
        on_quit=on_quit,
        on_hotkey_change=on_hotkey_change,
    )
    
    state.set_tray(tray)
    state.on_state_changed = lambda has_topmost, t=tray: t.update_icon(has_topmost)
    
    log.info(t('log.ready'))
    log.info(t('log.pin_hint', hotkey=hotkey.upper()))
    log.info(t('log.tray_hint'))
    
    try:
        tray.run()
    finally:
        on_quit()


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        _startup_failure(e)
