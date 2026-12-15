"""
settings_window.py  —  设置窗口模块
提供图形化配置界面，支持多语言
"""

import logging
import tkinter as tk
from tkinter import ttk, messagebox
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from ui.tray_app import TrayApp
    from config.config_manager import AppConfig

from core.i18n import t

log = logging.getLogger(__name__)

_settings_window: Optional[tk.Tk] = None


def show_settings_window(tray: 'TrayApp', config: 'AppConfig') -> None:
    """显示设置窗口"""
    global _settings_window
    
    if _settings_window is not None:
        try:
            _settings_window.lift()
            _settings_window.focus_force()
            return
        except tk.TclError:
            _settings_window = None
    
    _settings_window = tk.Tk()
    _settings_window.title(t('settings.title'))
    _settings_window.geometry("400x380")
    _settings_window.resizable(False, False)
    
    _settings_window.protocol("WM_DELETE_WINDOW", _on_close)
    
    _create_widgets(_settings_window, tray, config)
    
    _settings_window.mainloop()
    _settings_window = None


def _create_widgets(window: tk.Tk, tray: 'TrayApp', config: 'AppConfig') -> None:
    main_frame = ttk.Frame(window, padding="20")
    main_frame.pack(fill=tk.BOTH, expand=True)
    
    title_label = ttk.Label(
        main_frame, 
        text=f"⚙️ {t('settings.title')}",
        font=('Microsoft YaHei UI', 14, 'bold')
    )
    title_label.pack(pady=(0, 20))
    
    settings_frame = ttk.LabelFrame(main_frame, text=t('settings.general'), padding="10")
    settings_frame.pack(fill=tk.X, pady=(0, 15))
    
    notify_var = tk.BooleanVar(value=config.notify_on_topmost)
    notify_check = ttk.Checkbutton(
        settings_frame,
        text=t('settings.show_notifications'),
        variable=notify_var
    )
    notify_check.pack(anchor=tk.W, pady=5)
    
    hotkey_frame = ttk.LabelFrame(main_frame, text=t('settings.hotkey_section'), padding="10")
    hotkey_frame.pack(fill=tk.X, pady=(0, 15))
    
    hotkey_label = ttk.Label(hotkey_frame, text=t('settings.current_hotkey', hotkey=config.hotkey.upper()))
    hotkey_label.pack(side=tk.LEFT, padx=(0, 10))
    
    def _make_about_text(hotkey: str) -> str:
        return f"""{t('settings.version', version=config.version)}
{t('settings.author')}
{t('settings.license')}

{t('settings.hotkey_hint', hotkey=hotkey.upper())}"""
    
    def change_hotkey():
        from config import config_manager
        from ui.hotkey_dialog import show_hotkey_dialog
        new_hotkey = show_hotkey_dialog(config.hotkey, parent=window)
        if not new_hotkey:
            return
        if tray is not None and tray.on_hotkey_change:
            tray.on_hotkey_change(new_hotkey)
            actual_hotkey = config_manager.get().hotkey
        else:
            # 子进程模式（tray=None）：先持久化，父进程读回后热更新监听。
            # 不能先改 config.hotkey：config 即 _config_cache，提前就地修改
            # 会导致 config_manager.update() 认为无变化而跳过落盘。
            if not config_manager.update(hotkey=new_hotkey):
                messagebox.showerror(t('settings.save_failed'), t('settings.save_failed'))
                log.error("快捷键保存失败")
                return
            actual_hotkey = config_manager.get().hotkey
        config.hotkey = actual_hotkey
        hotkey_label.config(text=t('settings.current_hotkey', hotkey=actual_hotkey.upper()))
        about_label.config(text=_make_about_text(actual_hotkey))
    
    change_btn = ttk.Button(hotkey_frame, text=t('settings.change'), command=change_hotkey)
    change_btn.pack(side=tk.RIGHT)
    
    about_frame = ttk.LabelFrame(main_frame, text=t('settings.about'), padding="10")
    about_frame.pack(fill=tk.X, pady=(0, 15))
    
    about_text = _make_about_text(config.hotkey)
    
    about_label = ttk.Label(about_frame, text=about_text, justify=tk.LEFT)
    about_label.pack(anchor=tk.W)
    
    button_frame = ttk.Frame(main_frame)
    button_frame.pack(fill=tk.X, pady=(10, 0))
    
    def save_settings():
        from config import config_manager
        ok = config_manager.update(
            notify_on_topmost=notify_var.get(),
        )
        if ok:
            messagebox.showinfo(t('settings.saved'), t('settings.saved'))
            log.info("设置已保存")
        else:
            # 落盘失败不能报已保存：用户以为存上了，重启就丢
            messagebox.showerror(t('settings.save_failed'), t('settings.save_failed'))
            log.error("设置保存失败")
    
    save_btn = ttk.Button(button_frame, text=t('settings.save'), command=save_settings)
    save_btn.pack(side=tk.RIGHT, padx=(10, 0))
    
    close_btn = ttk.Button(button_frame, text=t('settings.close'), command=_on_close)
    close_btn.pack(side=tk.RIGHT)


def _on_close() -> None:
    global _settings_window
    if _settings_window:
        _settings_window.destroy()
        _settings_window = None
