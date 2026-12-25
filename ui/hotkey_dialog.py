"""
hotkey_dialog.py  —  快捷键设置对话框
支持快捷键录制和预设选择，多语言支持
"""

import logging
import tkinter as tk
from tkinter import ttk
from typing import Optional

from core.i18n import t

log = logging.getLogger(__name__)

_dialog_open: bool = False

# Tk keysym -> 配置/校验用的键名。命名主键（home/end/pageup 等）和
# Shift+数字（keysym 是 exclam/parenleft 这类符号名）以前不在表里，
# 录制时被直接丢弃：校验合法、监听器也支持的快捷键在对话框里录不进去，
# 按了没反应只能取消。Prior/Next 是 Tk 对 PageUp/PageDown 的 keysym。
_KEYSYM_ALIASES = {
    'control_l': 'ctrl', 'control_r': 'ctrl',
    'alt_l': 'alt', 'alt_r': 'alt',
    'shift_l': 'shift', 'shift_r': 'shift',
    'win_l': 'win', 'win_r': 'win',
    'super_l': 'super', 'super_r': 'super',
    'meta_l': 'super', 'meta_r': 'super',
    'escape': 'esc', 'return': 'enter',
    'prior': 'pageup', 'next': 'pagedown',
    'exclam': '1', 'at': '2', 'numbersign': '3', 'dollar': '4',
    'percent': '5', 'asciicircum': '6', 'ampersand': '7',
    'asterisk': '8', 'parenleft': '9', 'parenright': '0',
    **{f'kp_{i}': str(i) for i in range(10)},
}
_NAMED_MAIN_KEYS = frozenset({
    'space', 'tab', 'home', 'end', 'insert', 'delete', 'backspace',
})


def _recorded_key_name(keysym: str) -> Optional[str]:
    """把录制到的 Tk keysym 归一成配置键名，不可录制的键返回 None。"""
    key = keysym.lower()
    if key in _KEYSYM_ALIASES:
        return _KEYSYM_ALIASES[key]
    if key in _NAMED_MAIN_KEYS:
        return key
    if key.startswith('f') and key[1:].isdigit():
        return key
    if len(key) == 1 and key.isalnum():
        return key
    return None


def show_hotkey_dialog(current_hotkey: str, parent=None) -> Optional[str]:
    """
    显示快捷键设置对话框
    
    Args:
        current_hotkey: 当前快捷键
        
    Returns:
        新快捷键，如果取消则返回 None
    """
    global _dialog_open
    if _dialog_open:
        return None
    _dialog_open = True
    result = [None]
    
    root = None
    if parent is None:
        root = tk.Tk()
        root.withdraw()
        master = root
    else:
        master = parent

    dialog = tk.Toplevel(master)
    dialog.title(t('hotkey_dialog.title'))
    dialog.geometry("350x280")
    dialog.resizable(False, False)
    if parent is not None:
        dialog.transient(parent)
    dialog.grab_set()
    
    frame = ttk.Frame(dialog, padding="20")
    frame.pack(fill=tk.BOTH, expand=True)
    
    title_label = ttk.Label(
        frame,
        text=t('hotkey_dialog.header'),
        font=('Microsoft YaHei UI', 12, 'bold')
    )
    title_label.pack(pady=(0, 15))
    
    hotkey_var = tk.StringVar(master=dialog, value=current_hotkey.upper())
    
    record_frame = ttk.LabelFrame(frame, text=t('hotkey_dialog.record_section'), padding="10")
    record_frame.pack(fill=tk.X, pady=(0, 10))
    
    hotkey_display = ttk.Label(
        record_frame,
        textvariable=hotkey_var,
        font=('Consolas', 16, 'bold'),
        anchor=tk.CENTER
    )
    hotkey_display.pack(fill=tk.X, pady=5)
    
    recording_label = ttk.Label(record_frame, text=t('hotkey_dialog.hint'))
    recording_label.pack()
    
    is_recording = [False]
    recorded_keys = []
    held_modifiers: dict[str, set[str]] = {}
    modifiers = {'ctrl', 'alt', 'shift', 'win', 'super'}
    
    def start_recording():
        is_recording[0] = True
        recorded_keys.clear()
        held_modifiers.clear()
        hotkey_var.set(t('hotkey_dialog.press_keys'))
        record_btn.config(text=t('hotkey_dialog.recording'))
        dialog.focus_set()
    
    def on_key_press(event):
        if not is_recording[0]:
            return
        
        key = _recorded_key_name(event.keysym)
        if key is None:
            return
        
        if key in modifiers:
            held_modifiers.setdefault(key, set()).add(event.keysym.lower())
        
        if key not in recorded_keys:
            recorded_keys.append(key)
            hotkey_var.set('+'.join(k.upper() for k in recorded_keys))
        
        if any(k not in modifiers for k in recorded_keys):
            is_recording[0] = False
            record_btn.config(text=t('hotkey_dialog.start_recording'))
    
    def on_key_release(event):
        if not is_recording[0]:
            return
        
        if any(k not in modifiers for k in recorded_keys):
            is_recording[0] = False
            record_btn.config(text=t('hotkey_dialog.start_recording'))
            return
        
        key = _recorded_key_name(event.keysym)
        if key not in modifiers:
            return
        
        held = held_modifiers.get(key)
        if held is not None:
            held.discard(event.keysym.lower())
            if held:
                return
            del held_modifiers[key]
        
        if key in recorded_keys:
            recorded_keys.remove(key)
            if recorded_keys:
                hotkey_var.set('+'.join(k.upper() for k in recorded_keys))
            else:
                hotkey_var.set(t('hotkey_dialog.press_keys'))
    
    dialog.bind('<KeyPress>', on_key_press)
    dialog.bind('<KeyRelease>', on_key_release)
    
    record_btn = ttk.Button(record_frame, text=t('hotkey_dialog.start_recording'), command=start_recording)
    record_btn.pack(pady=10)
    
    preset_frame = ttk.LabelFrame(frame, text=t('hotkey_dialog.preset_section'), padding="10")
    preset_frame.pack(fill=tk.X, pady=(0, 10))
    
    presets = ["ctrl+space", "ctrl+f9", "ctrl+f12", "alt+space", "ctrl+alt+t"]
    
    preset_buttons_frame = ttk.Frame(preset_frame)
    preset_buttons_frame.pack()
    
    for i, preset in enumerate(presets):
        btn = ttk.Button(
            preset_buttons_frame,
            text=preset.upper(),
            width=10,
            command=lambda p=preset: hotkey_var.set(p.upper())
        )
        btn.grid(row=i // 3, column=i % 3, padx=2, pady=2)
    
    button_frame = ttk.Frame(frame)
    button_frame.pack(fill=tk.X, pady=(15, 0))
    
    def on_ok():
        new_hotkey = hotkey_var.get().lower()
        from config.config_manager import validate_hotkey
        if validate_hotkey(new_hotkey):
            result[0] = new_hotkey
        else:
            from tkinter import messagebox
            messagebox.showwarning(
                t('hotkey_dialog.invalid_title'),
                t('hotkey_dialog.invalid_message')
            )
            return
        dialog.destroy()
    
    def on_cancel():
        dialog.destroy()
    
    ok_btn = ttk.Button(button_frame, text=t('hotkey_dialog.ok'), command=on_ok)
    ok_btn.pack(side=tk.RIGHT, padx=(10, 0))
    
    cancel_btn = ttk.Button(button_frame, text=t('hotkey_dialog.cancel'), command=on_cancel)
    cancel_btn.pack(side=tk.RIGHT)
    
    try:
        dialog.wait_window()
    finally:
        if root is not None:
            root.destroy()
        _dialog_open = False
    
    return result[0]
