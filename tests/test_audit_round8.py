"""第八轮审计回归测试：快捷键录制对话框处理修饰键松开与左右同名修饰键计数。"""

import contextlib
import importlib
import os
import sys
import types
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import i18n


@contextlib.contextmanager
def _load_module_with_stubs(module_name: str, stubs: dict):
    saved_modules = {name: sys.modules.get(name) for name in (*stubs.keys(), module_name)}
    parent_name, attr_name = module_name.rsplit(".", 1)
    parent_mod = sys.modules.get(parent_name)
    had_parent_attr = parent_mod is not None and hasattr(parent_mod, attr_name)
    saved_parent_attr = getattr(parent_mod, attr_name, None) if had_parent_attr else None

    sys.modules.pop(module_name, None)
    if parent_mod is not None and hasattr(parent_mod, attr_name):
        delattr(parent_mod, attr_name)
    for name, mod in stubs.items():
        sys.modules[name] = mod

    try:
        yield importlib.import_module(module_name)
    finally:
        for name, orig in saved_modules.items():
            if orig is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = orig
        parent_after = sys.modules.get(parent_name)
        if parent_after is not None:
            if had_parent_attr:
                setattr(parent_after, attr_name, saved_parent_attr)
            elif hasattr(parent_after, attr_name):
                delattr(parent_after, attr_name)


class _DialogSession:
    """封装 stub tkinter 对话框状态，驱动真实的 show_hotkey_dialog 闭包。"""

    def __init__(self, driver):
        self._driver = driver
        self.dialog = None
        self.hotkey_var = None
        self.buttons = []
        self.warnings = []
        self.destroyed = False

    def _find_button(self, text: str):
        for btn in self.buttons:
            if btn.text == text:
                return btn
        raise AssertionError(f"Button not found: {text!r}")

    @property
    def display(self) -> str:
        return self.hotkey_var.get()

    @property
    def record_button(self):
        return self.buttons[0]

    def start_recording(self) -> None:
        self.record_button.invoke()

    def press(self, keysym: str) -> None:
        handler = self.dialog.bindings["<KeyPress>"]
        handler(types.SimpleNamespace(keysym=keysym))

    def release(self, keysym: str) -> None:
        handler = self.dialog.bindings["<KeyRelease>"]
        handler(types.SimpleNamespace(keysym=keysym))

    def click_ok(self) -> None:
        self._find_button(i18n.t("hotkey_dialog.ok")).invoke()

    def click_cancel(self) -> None:
        self._find_button(i18n.t("hotkey_dialog.cancel")).invoke()


def _make_tkinter_stubs(session: _DialogSession):
    tk_mod = types.ModuleType("tkinter")
    ttk_mod = types.ModuleType("tkinter.ttk")
    messagebox_mod = types.ModuleType("tkinter.messagebox")

    tk_mod.BOTH = "both"
    tk_mod.X = "x"
    tk_mod.CENTER = "center"
    tk_mod.RIGHT = "right"

    class _FakeWidget:
        def __init__(self, *args, **kwargs):
            self.kwargs = dict(kwargs)

        def pack(self, *args, **kwargs):
            return None

        def grid(self, *args, **kwargs):
            return None

        def config(self, **kwargs):
            self.kwargs.update(kwargs)

    class _FakeButton(_FakeWidget):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.text = kwargs.get("text", "")
            self.command = kwargs.get("command")
            session.buttons.append(self)

        def config(self, **kwargs):
            super().config(**kwargs)
            if "text" in kwargs:
                self.text = kwargs["text"]

        def invoke(self):
            if self.command is not None:
                self.command()

    class _FakeStringVar:
        def __init__(self, master=None, value=""):
            self._value = value
            session.hotkey_var = self

        def get(self) -> str:
            return self._value

        def set(self, value: str) -> None:
            self._value = value

    class _FakeRoot:
        def withdraw(self):
            return None

        def destroy(self):
            return None

    class _FakeToplevel:
        def __init__(self, master=None):
            self.master = master
            self.bindings = {}
            self.focused = False
            session.dialog = self

        def title(self, *args, **kwargs):
            return None

        def geometry(self, *args, **kwargs):
            return None

        def resizable(self, *args, **kwargs):
            return None

        def transient(self, *args, **kwargs):
            return None

        def grab_set(self):
            return None

        def focus_set(self):
            self.focused = True

        def bind(self, sequence, func):
            self.bindings[sequence] = func

        def wait_window(self):
            session._driver(session)

        def destroy(self):
            session.destroyed = True

    def _showwarning(title, message):
        session.warnings.append((title, message))

    tk_mod.Tk = _FakeRoot
    tk_mod.Toplevel = _FakeToplevel
    tk_mod.StringVar = _FakeStringVar
    tk_mod.ttk = ttk_mod
    tk_mod.messagebox = messagebox_mod

    ttk_mod.Frame = _FakeWidget
    ttk_mod.Label = _FakeWidget
    ttk_mod.LabelFrame = _FakeWidget
    ttk_mod.Button = _FakeButton

    messagebox_mod.showwarning = _showwarning

    return {
        "tkinter": tk_mod,
        "tkinter.ttk": ttk_mod,
        "tkinter.messagebox": messagebox_mod,
    }


def _run_dialog(driver, current_hotkey: str = "ctrl+f9"):
    session = _DialogSession(driver)
    stubs = _make_tkinter_stubs(session)
    with _load_module_with_stubs("ui.hotkey_dialog", stubs) as hotkey_dialog:
        result = hotkey_dialog.show_hotkey_dialog(current_hotkey)
        dialog_open_after = hotkey_dialog._dialog_open
    return result, session, dialog_open_after


class TestHotkeyDialogModifierRelease(unittest.TestCase):
    """快捷键录制时修饰键松开与左右同名修饰键计数行为回归测试。"""

    def setUp(self):
        i18n.init("zh_CN")

    def tearDown(self):
        i18n.init("zh_CN")

    def test_ctrl_press_release_then_space_does_not_record_ctrl_space(self):
        observed = {}

        def driver(ctx: _DialogSession):
            ctx.start_recording()
            observed["prompt"] = ctx.display
            ctx.press("Control_L")
            observed["after_ctrl_press"] = ctx.display
            ctx.release("Control_L")
            observed["after_ctrl_release"] = ctx.display
            ctx.press("space")
            observed["after_space_press"] = ctx.display
            observed["btn_after_space"] = ctx.record_button.text
            ctx.click_ok()
            observed["destroyed_after_invalid_ok"] = ctx.destroyed
            ctx.click_cancel()

        result, session, dialog_open = _run_dialog(driver)

        self.assertIsNone(result)
        self.assertFalse(dialog_open)
        self.assertEqual(observed["prompt"], i18n.t("hotkey_dialog.press_keys"))
        self.assertEqual(observed["after_ctrl_press"], "CTRL")
        self.assertEqual(observed["after_ctrl_release"], i18n.t("hotkey_dialog.press_keys"))
        self.assertEqual(observed["after_space_press"], "SPACE")
        self.assertEqual(observed["btn_after_space"], i18n.t("hotkey_dialog.start_recording"))
        self.assertFalse(observed["destroyed_after_invalid_ok"])
        self.assertEqual(len(session.warnings), 1)

    def test_sequential_ctrl_and_alt_releases_then_space_not_recorded_as_combo(self):
        observed = {}

        def driver(ctx: _DialogSession):
            ctx.start_recording()
            ctx.press("Control_L")
            ctx.release("Control_L")
            ctx.press("Alt_L")
            observed["after_alt_press"] = ctx.display
            ctx.release("Alt_L")
            observed["after_alt_release"] = ctx.display
            ctx.press("space")
            observed["after_space"] = ctx.display
            ctx.click_ok()
            ctx.click_cancel()

        result, session, dialog_open = _run_dialog(driver)

        self.assertIsNone(result)
        self.assertFalse(dialog_open)
        self.assertEqual(observed["after_alt_press"], "ALT")
        self.assertEqual(observed["after_alt_release"], i18n.t("hotkey_dialog.press_keys"))
        self.assertEqual(observed["after_space"], "SPACE")
        self.assertEqual(len(session.warnings), 1)

    def test_ctrl_held_alt_press_release_then_space_records_ctrl_space(self):
        observed = {}

        def driver(ctx: _DialogSession):
            ctx.start_recording()
            ctx.press("Control_L")
            ctx.press("Alt_L")
            observed["both_held"] = ctx.display
            ctx.release("Alt_L")
            observed["after_alt_release"] = ctx.display
            ctx.press("space")
            observed["after_space_press"] = ctx.display
            ctx.release("space")
            ctx.release("Control_L")
            observed["after_all_released"] = ctx.display
            ctx.click_ok()

        result, session, dialog_open = _run_dialog(driver)

        self.assertEqual(result, "ctrl+space")
        self.assertFalse(dialog_open)
        self.assertEqual(observed["both_held"], "CTRL+ALT")
        self.assertEqual(observed["after_alt_release"], "CTRL")
        self.assertEqual(observed["after_space_press"], "CTRL+SPACE")
        self.assertEqual(observed["after_all_released"], "CTRL+SPACE")
        self.assertEqual(session.warnings, [])

    def test_left_and_right_ctrl_held_release_left_then_space_still_records_ctrl_space(self):
        observed = {}

        def driver(ctx: _DialogSession):
            ctx.start_recording()
            ctx.press("Control_L")
            ctx.press("Control_R")
            ctx.release("Control_L")
            observed["after_left_release"] = ctx.display
            ctx.press("space")
            observed["after_space"] = ctx.display
            ctx.click_ok()

        result, session, dialog_open = _run_dialog(driver)

        self.assertEqual(result, "ctrl+space")
        self.assertFalse(dialog_open)
        self.assertEqual(observed["after_left_release"], "CTRL")
        self.assertEqual(observed["after_space"], "CTRL+SPACE")
        self.assertEqual(session.warnings, [])

    def test_left_and_right_ctrl_both_released_clears_ctrl(self):
        observed = {}

        def driver(ctx: _DialogSession):
            ctx.start_recording()
            ctx.press("Control_L")
            ctx.press("Control_R")
            ctx.release("Control_L")
            observed["after_left_release"] = ctx.display
            ctx.release("Control_R")
            observed["after_right_release"] = ctx.display
            ctx.click_cancel()

        result, _, dialog_open = _run_dialog(driver)

        self.assertIsNone(result)
        self.assertFalse(dialog_open)
        self.assertEqual(observed["after_left_release"], "CTRL")
        self.assertEqual(observed["after_right_release"], i18n.t("hotkey_dialog.press_keys"))

    def test_ctrl_held_plus_space_records_ctrl_space(self):
        observed = {}

        def driver(ctx: _DialogSession):
            ctx.start_recording()
            ctx.press("Control_L")
            ctx.press("space")
            observed["recorded"] = ctx.display
            ctx.release("space")
            ctx.release("Control_L")
            observed["after_release"] = ctx.display
            ctx.click_ok()

        result, session, dialog_open = _run_dialog(driver)

        self.assertEqual(result, "ctrl+space")
        self.assertFalse(dialog_open)
        self.assertEqual(observed["recorded"], "CTRL+SPACE")
        self.assertEqual(observed["after_release"], "CTRL+SPACE")
        self.assertEqual(session.warnings, [])

    def test_start_recording_clears_held_modifiers_and_handles_auto_repeat(self):
        observed = {}

        def driver(ctx: _DialogSession):
            ctx.start_recording()
            ctx.press("Control_L")
            # 未松开 Control_L 就重新开始录制，held 应一并清空
            ctx.start_recording()
            observed["after_restart"] = ctx.display
            # 模拟系统按键自动重复：同一修饰键连续 KeyPress 后单次 KeyRelease 应清空
            ctx.press("Control_R")
            ctx.press("Control_R")
            ctx.press("Control_R")
            ctx.release("Control_R")
            observed["after_repeat_release"] = ctx.display
            ctx.click_cancel()

        result, _, dialog_open = _run_dialog(driver)

        self.assertIsNone(result)
        self.assertFalse(dialog_open)
        self.assertEqual(observed["after_restart"], i18n.t("hotkey_dialog.press_keys"))
        self.assertEqual(observed["after_repeat_release"], i18n.t("hotkey_dialog.press_keys"))


if __name__ == "__main__":
    unittest.main()
