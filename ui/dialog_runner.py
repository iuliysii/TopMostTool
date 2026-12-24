import json
import os
import sys
import tkinter as tk

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from config import config_manager
from core.i18n import init as init_i18n


def ensure_stdio_for_ipc() -> None:
    """打包 --noconsole 时 sys.stdout 为 None，但父进程 capture 的 fd 仍可用。

    print() 在 stdout 为 None 时会静默丢弃内容，托盘进程读到空输出后
    把成功关闭的对话框当成失败，快捷键修改也会丢失。
    """
    for fd, attr, mode in ((0, "stdin", "r"), (1, "stdout", "w"), (2, "stderr", "w")):
        if getattr(sys, attr) is not None:
            continue
        try:
            stream = os.fdopen(os.dup(fd), mode, encoding="utf-8", errors="replace")
            setattr(sys, attr, stream)
        except OSError:
            if fd != 0:
                setattr(sys, attr, open(os.devnull, "w", encoding="utf-8"))


def emit_dialog_result(payload: dict) -> None:
    """把对话框结果写到 IPC 通道。优先 stdout，否则直接写 fd 1。"""
    line = json.dumps(payload) + "\n"
    stream = sys.stdout
    if stream is not None:
        try:
            stream.write(line)
            stream.flush()
            return
        except Exception:
            pass
    os.write(1, line.encode("utf-8"))


def main() -> None:
    ensure_stdio_for_ipc()
    if len(sys.argv) < 2:
        sys.exit(1)

    mode = sys.argv[1]
    config = config_manager.load()
    # 必须 init：set_language(默认 zh_CN) 会因与默认值相同提前返回，
    # 翻译从未加载，对话框全是键名
    init_i18n(getattr(config, "language", None))

    if mode == "hotkey":
        current_hotkey = sys.argv[2] if len(sys.argv) > 2 else config.hotkey
        root = tk.Tk()
        root.withdraw()
        from ui.hotkey_dialog import show_hotkey_dialog
        new_hotkey = show_hotkey_dialog(current_hotkey, parent=root)
        try:
            root.destroy()
        except Exception:
            pass
        emit_dialog_result({"hotkey": new_hotkey})
    elif mode == "settings":
        before = (config.notify_on_topmost, config.hotkey)
        from ui.settings_window import show_settings_window
        show_settings_window(None, config)
        after_cfg = config_manager.load()
        after = (after_cfg.notify_on_topmost, after_cfg.hotkey)
        emit_dialog_result({"saved": before != after, "hotkey": after_cfg.hotkey})
    else:
        sys.exit(1)


if __name__ == "__main__":
    main()
