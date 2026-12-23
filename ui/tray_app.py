"""
tray_app.py  —  系统托盘应用模块
支持动态菜单、设置界面、状态同步、多语言、跨平台
"""

import json
import logging
import os
import subprocess
import sys
import threading
from typing import Callable, Optional

from PIL import Image, ImageDraw
import pystray
from pystray import MenuItem as item, Menu


def _get_root_dir() -> str:
    """获取项目根目录路径"""
    if getattr(sys, 'frozen', False):
        if hasattr(sys, '_MEIPASS'):
            return sys._MEIPASS
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


ROOT_DIR = _get_root_dir()
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from core.i18n import t, get_language, set_language, get_supported_languages, on_change
from config import config_manager

log = logging.getLogger(__name__)


class TrayApp:
    """系统托盘应用"""
    
    def __init__(
        self,
        on_clear_all: Optional[Callable] = None,
        on_unpin_window: Optional[Callable[[int], None]] = None,
        on_quit: Optional[Callable] = None,
        on_hotkey_change: Optional[Callable[[str], None]] = None,
    ):
        self.on_clear_all = on_clear_all
        self.on_unpin_window = on_unpin_window
        self.on_quit = on_quit
        self.on_hotkey_change = on_hotkey_change
        self._window_manager = None
        self._dialog_lock = threading.Lock()
        
        self._menu_cache: Optional[list] = None
        self._menu_cache_time: float = 0
        self._cache_ttl: float = 1.0
        
        self.icon_active = self._load_icon(True)
        self.icon_inactive = self._load_icon(False)
        
        self.icon = pystray.Icon(
            "TopMostTool",
            self.icon_inactive,
            t('tray.title'),
            menu=Menu(self._generate_menu)
        )
        
        config_manager.on_change(self._on_config_changed)
        on_change(self._on_language_changed)
    
    def _load_icon(self, active: bool) -> Image.Image:
        # Prefer state-specific icons; fall back to the shipped icon.png
        # (the repo has no icon_active/inactive.png, so without this the
        # tray always showed the hand-drawn placeholder).
        filename = "icon_active.png" if active else "icon_inactive.png"
        for name in (filename, "icon.png"):
            filepath = os.path.join(ROOT_DIR, "assets", name)
            if not os.path.exists(filepath):
                continue
            try:
                with Image.open(filepath) as img:
                    icon = img.convert("RGBA").resize((64, 64))
                if not active and name == "icon.png":
                    # Grey + fade the shared icon so state stays visible.
                    grey = icon.convert("L").convert("RGBA")
                    grey.putalpha(icon.getchannel("A").point(lambda a: a * 3 // 5))
                    icon = grey
                return icon
            except Exception as e:
                log.debug(f"图标加载失败: {filepath}, {e}")
        return self._create_default_icon(active)
    
    def _create_default_icon(self, active: bool) -> Image.Image:
        img = Image.new('RGBA', (64, 64), (255, 255, 255, 0))
        draw = ImageDraw.Draw(img)
        color = (30, 78, 140, 255) if active else (80, 80, 80, 255)
        
        draw.ellipse((20, 10, 44, 34), fill=color)
        draw.rectangle((28, 34, 36, 44), fill=color)
        draw.polygon([(28, 44), (36, 44), (32, 60)], fill=color)
        
        return img
    
    def _generate_menu(self):
        config = config_manager.get()
        
        yield item('📌 ' + t('app_name'), lambda: None, enabled=False)
        yield pystray.Menu.SEPARATOR
        
        yield item(
            t('tray.hotkey_label', hotkey=config.hotkey.upper()),
            self._show_hotkey_settings,
            default=True
        )
        
        yield pystray.Menu.SEPARATOR
        
        yield from self._generate_topmost_submenu()
        
        yield pystray.Menu.SEPARATOR
        
        yield item(t('tray.unpin_all'), self._on_clear_all_click)
        
        yield pystray.Menu.SEPARATOR
        
        yield item(t('tray.settings'), self._show_settings)
        
        from platforms import get_platform
        platform = get_platform()
        
        if platform == 'windows':
            is_autostart = config_manager.get_autostart()
            prefix = '✅ ' if is_autostart else '   '
            yield item(f'{prefix}{t("tray.autostart")}', self._toggle_autostart)
        
        yield from self._generate_language_submenu()
        
        yield pystray.Menu.SEPARATOR
        
        yield item(t('tray.exit'), self._on_quit_click)
    
    def _generate_topmost_submenu(self):
        from platforms import get_window_manager
        from core.app_state import get_state

        entries = []
        try:
            if self._window_manager is None:
                self._window_manager = get_window_manager()
            # 只列本工具自己置顶的窗口，不碰其他软件的置顶窗口；
            # 顺手清理已失效/被复用的句柄，并核对受管窗口当前是否仍处于置顶状态
            state = get_state()
            state.prune(self._window_manager.is_window_valid)

            remaining_hwnds = []
            for hwnd in state.get_hwnds():
                if not hwnd:
                    continue
                try:
                    still_topmost = self._window_manager.query_topmost(hwnd)
                except Exception as e:
                    log.debug(f"核对窗口置顶状态失败，保留记录 hwnd={hwnd}: {e}")
                    remaining_hwnds.append(hwnd)
                    continue
                if still_topmost is None:
                    log.debug(f"核对窗口置顶状态失败，保留记录 hwnd={hwnd}")
                    remaining_hwnds.append(hwnd)
                    continue
                if still_topmost is False:
                    state.remove_hwnd(hwnd)
                else:
                    remaining_hwnds.append(hwnd)

            titles_by_hwnd = {}
            if remaining_hwnds:
                try:
                    for w in self._window_manager.get_topmost_windows():
                        if isinstance(w, dict):
                            hwnd = w.get("hwnd")
                            title = w.get("title") or ""
                        else:
                            try:
                                hwnd, title = w
                            except Exception:
                                continue
                            title = title or ""
                        if hwnd and (hwnd not in titles_by_hwnd or not titles_by_hwnd[hwnd].strip()):
                            titles_by_hwnd[hwnd] = title
                except Exception as e:
                    log.debug(f"枚举置顶窗口失败，回退使用受管记录: {e}")

            entries = [(hwnd, titles_by_hwnd.get(hwnd, "")) for hwnd in remaining_hwnds]
        except Exception:
            entries = []
        
        if not entries:
            yield item(t('tray.topmost_windows'), Menu(item(t('tray.no_topmost_windows'), lambda: None, enabled=False)))
            return
        
        untitled_count = sum(1 for _, title in entries if not title.strip())
        untitled_label = t('tray.untitled_window') if untitled_count else ""
        
        submenu_items = []
        for hwnd, title in entries:
            if title.strip():
                display_title = title[:30] + ('...' if len(title) > 30 else '')
            elif untitled_count > 1:
                display_title = f"{untitled_label} #{hwnd}"
            else:
                display_title = untitled_label
            submenu_items.append(
                item(f'📌 {display_title}', self._create_unpin_callback(hwnd))
            )
        
        if submenu_items:
            yield item(t('tray.topmost_windows'), Menu(*submenu_items))
        else:
            yield item(t('tray.topmost_windows'), Menu(item(t('tray.no_topmost_windows'), lambda: None, enabled=False)))
    
    def _generate_language_submenu(self):
        current_lang = get_language()
        supported = get_supported_languages()
        
        menu_items = []
        for lang_code, lang_name in supported.items():
            prefix = '✅ ' if lang_code == current_lang else '   '
            menu_items.append(
                item(f'{prefix}{lang_name}', self._create_language_callback(lang_code))
            )
        
        yield pystray.Menu.SEPARATOR
        yield item(f'🌐 {t("language.current")}', Menu(*menu_items))
    
    def _create_language_callback(self, lang_code: str):
        def callback(icon, item):
            def task():
                if not config_manager.update(language=lang_code):
                    log.error(f"语言配置保存失败: {lang_code}")
                    self.notify(t('language.current'), t('settings.save_failed'), force=True)
                    return
                set_language(lang_code)
                icon.update_menu()
            threading.Thread(target=task, daemon=True).start()
        return callback
    
    def _create_unpin_callback(self, hwnd: int):
        def callback(icon, item):
            def task():
                try:
                    if self.on_unpin_window is not None:
                        self.on_unpin_window(hwnd)
                    else:
                        from platforms import get_window_manager
                        window_manager = get_window_manager()
                        window_manager.set_topmost(hwnd, False)
                    icon.update_menu()
                except Exception as e:
                    log.error(f"取消置顶失败 hwnd={hwnd}: {e}")
            threading.Thread(target=task, daemon=True).start()
        return callback
    
    def _on_clear_all_click(self, icon, item):
        if self.on_clear_all:
            def task():
                self.on_clear_all()
                icon.update_menu()
            threading.Thread(target=task, daemon=True).start()
    
    def _on_quit_click(self, icon, item):
        def task():
            try:
                if self.on_quit:
                    self.on_quit()
            except Exception as e:
                log.error(f"退出清理回调异常: {e}")
            finally:
                icon.stop()
        threading.Thread(target=task, daemon=True).start()
    
    def _toggle_autostart(self, icon, item):
        def task():
            try:
                current = config_manager.get_autostart()
                config_manager.set_autostart(not current)
                icon.update_menu()
            except PermissionError:
                self.notify(t('notifications.permission_denied'), t('notifications.run_as_admin'), force=True)
            except Exception as e:
                log.error(f"切换自启失败: {e}")
        threading.Thread(target=task, daemon=True).start()
    
    @staticmethod
    def _dialog_command(mode: str, *args: str) -> list:
        """对话框子进程命令。frozen 时 exe 不认 -m，用 --dialog 参数。"""
        if getattr(sys, 'frozen', False):
            return [sys.executable, "--dialog", mode, *args]
        return [sys.executable, "-m", "ui.dialog_runner", mode, *args]

    def _show_settings(self, icon, item):
        if not self._dialog_lock.acquire(blocking=False):
            log.info("对话框已打开，忽略重复打开设置窗口")
            return

        def task():
            try:
                before_hotkey = config_manager.get().hotkey
                res = subprocess.run(
                    self._dialog_command("settings"),
                    capture_output=True,
                    text=True,
                    cwd=ROOT_DIR,
                )
                if res.returncode != 0:
                    log.error(f"打开设置窗口失败 (exit {res.returncode}): {res.stderr.strip()}")
                    self.notify(t('tray.settings'), t('notifications.dialog_failed'), force=True)
                    return
                data = json.loads(res.stdout.strip().splitlines()[-1])
                config_manager.load()
                # 设置里改的快捷键必须真正生效，不能只落盘
                new_hotkey = data.get("hotkey") or config_manager.get().hotkey
                if new_hotkey != before_hotkey and self.on_hotkey_change:
                    self.on_hotkey_change(new_hotkey)
                icon.update_menu()
            except Exception as e:
                log.error(f"打开设置窗口失败: {e}")
                self.notify(t('tray.settings'), t('notifications.dialog_failed'), force=True)
            finally:
                self._dialog_lock.release()

        try:
            threading.Thread(target=task, daemon=True).start()
        except Exception:
            self._dialog_lock.release()
            raise
    
    def _show_hotkey_settings(self, icon, item):
        if not self._dialog_lock.acquire(blocking=False):
            log.info("对话框已打开，忽略重复打开快捷键设置")
            return

        def task():
            try:
                res = subprocess.run(
                    self._dialog_command("hotkey", config_manager.get().hotkey),
                    capture_output=True,
                    text=True,
                    cwd=ROOT_DIR,
                )
                if res.returncode != 0:
                    log.error(f"打开快捷键设置失败 (exit {res.returncode}): {res.stderr.strip()}")
                    self.notify(t('hotkey_dialog.title'), t('notifications.dialog_failed'), force=True)
                    return
                data = json.loads(res.stdout.strip().splitlines()[-1])
                new_hotkey = data.get("hotkey")
                if new_hotkey and self.on_hotkey_change:
                    self.on_hotkey_change(new_hotkey)
                    icon.update_menu()
            except Exception as e:
                log.error(f"打开快捷键设置失败: {e}")
                self.notify(t('hotkey_dialog.title'), t('notifications.dialog_failed'), force=True)
            finally:
                self._dialog_lock.release()

        try:
            threading.Thread(target=task, daemon=True).start()
        except Exception:
            self._dialog_lock.release()
            raise
    
    def _on_config_changed(self, config: config_manager.AppConfig) -> None:
        try:
            self.icon.update_menu()
        except Exception:
            pass
    
    def _on_language_changed(self, lang: str) -> None:
        try:
            self.icon.title = t('tray.title')
            self.icon.update_menu()
        except Exception:
            pass
    
    def run(self) -> None:
        self.icon.run()
    
    def notify(self, title: str, msg: str, force: bool = False) -> None:
        if not force:
            config = config_manager.get()
            if not config.notify_on_topmost:
                return
        
        if self.icon.HAS_NOTIFICATION:
            self.icon.notify(msg, title)
    
    def update_icon(self, has_topmost: bool) -> None:
        self.icon.icon = self.icon_active if has_topmost else self.icon_inactive
    
    def stop(self) -> None:
        self.icon.stop()
    
    def update_menu(self) -> None:
        self.icon.update_menu()
