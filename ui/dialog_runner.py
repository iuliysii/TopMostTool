import json
import os
import sys
import tkinter as tk

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from config import config_manager
from core.i18n import init as init_i18n


def main() -> None:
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
        print(json.dumps({"hotkey": new_hotkey}))
    elif mode == "settings":
        before = (config.notify_on_topmost, config.show_title_prefix, config.hotkey)
        from ui.settings_window import show_settings_window
        show_settings_window(None, config)
        after_cfg = config_manager.load()
        after = (after_cfg.notify_on_topmost, after_cfg.show_title_prefix, after_cfg.hotkey)
        print(json.dumps({"saved": before != after, "hotkey": after_cfg.hotkey}))
    else:
        sys.exit(1)


if __name__ == "__main__":
    main()
