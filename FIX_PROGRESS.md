# TopMostTool 修复进度

仓库：iuliysii/TopMostTool，基线远程 HEAD e297404（本地未同步，工作树含该提交内容）。
基线测试：42 passed、10 skipped、1 failed（test_required_modules_import，因无 X11，系既存问题）。

格式：编号 | 文件 | 改动摘要 | 验证结果

## 待修
（以下逐行补）

## 已修
- U7 | ui/hotkey_dialog.py + ui/settings_window.py | hotkey_dialog 改用函数内局部变量 result=[None] 替代模块全局 _dialog_result，加 _dialog_open 防重入标志（已打开时直接 return None，try/finally 确保复位）；settings_window 抽出 _make_about_text(hotkey)，change_hotkey 时同时刷新 hotkey_label 与 about_label。注：Gemini 原补丁误用 utils.i18n 导入且过度重构，已按实际代码修正为最小改动 | 通过（py_compile OK；pytest 42 passed、10 skipped、1 failed=既存 X11）
- L6 | platforms/linux/window_manager.py + main.py | Linux window_manager 增加显式 close() 方法（加锁、关闭 display 并置 None、可重复调用）；__del__ 改为只调 self.close()；main.py 的 on_quit 退出时显式调 _window_manager.close()（hasattr 保护，跨平台安全）。注：Gemini 原补丁的 main.py 上下文有误，已按实际代码修正 | 通过（py_compile OK；pytest 42 passed、10 skipped、1 failed=既存 X11）
- W7 | main.py | log.info(t('log.starting')) 移到 init_i18n 之后；tray.run() 用 try/finally 包裹确保清理；on_quit 加模块级 _quit_done 防重入标志。注：Gemini 原补丁的 on_quit 上下文与实际代码不符，已按实际代码修正 | 通过（py_compile OK；pytest 42 passed、10 skipped、1 failed=既存 X11）
- M9 | platforms/macos/hotkey_listener.py | _parse_hotkey 对分段 strip+lower 并归一化别名（option→alt、command→cmd、control→ctrl） | 通过（py_compile OK；pytest 42 passed、10 skipped、1 failed=既存 X11）
- U6 | ui/tray_app.py | TrayApp 初始化时缓存 self._window_manager=None，_generate_topmost_submenu 延迟创建一次并复用，不再每次开菜单新建实例（Linux 下避免 X11 Display 连接泄漏）；注：Gemini 原补丁的 __init__ 上下文有误，已按实际代码修正 | 通过（py_compile OK；pytest 42 passed、10 skipped、1 failed=既存 X11）
- U5 | ui/tray_app.py + main.py | TrayApp 增加 on_unpin_window 回调，main.py 提供 on_unpin_window（set_topmost 成功后 state.remove_hwnd 并通知；PermissionError 记 warning 并通知；失败不更新状态）；_create_unpin_callback 优先走回调、未提供时回退直接 set_topmost；_on_clear_all_click 把 update_menu 移到子线程任务内、on_clear_all 完成后执行。注：Gemini 原补丁误用了不存在的 get_window_title 与 i18n 键，已按实际 API 修正 | 通过（py_compile OK；pytest 42 passed、10 skipped、1 failed=既存 X11）
- U4 | ui/hotkey_dialog.py | on_ok 重构：单键（不含 '+'）、空值、无修饰键、段数<2 时一律弹 warning 并 return 不关闭对话框；只有含修饰键且 >=2 段时才赋值并 destroy（原不含 '+' 时静默 destroy 丢弃修改） | 通过（py_compile OK；pytest 42 passed、10 skipped、1 failed=既存 X11）
- W6 | platforms/windows/window_manager.py | get_topmost_windows 排除本进程窗口、WS_EX_TOOLWINDOW（除非含 WS_EX_APPWINDOW）、类名 Shell_TrayWnd/Progman 的系统窗口；加 import os | 通过（py_compile OK；pytest 42 passed、10 skipped、1 failed=既存 X11）
- W5 | platforms/windows/window_manager.py | set_topmost 只有 error_code==5（ERROR_ACCESS_DENIED）且非管理员时才抛 PermissionError，其余错误记日志返回 False（原非管理员下所有未知错误都误判为权限不足） | 通过（py_compile OK；pytest 42 passed、10 skipped、1 failed=既存 X11）
- W4 | platforms/windows/hotkey_listener.py + main.py | _register 保存 self._hook 句柄，_unregister 优先按句柄注销（无句柄才回退字符串）；_register 失败时向上抛异常；main.py 的 on_hotkey_change 先调 update_hotkey 成功后再写配置，失败则记错不写坏配置 | 通过（py_compile OK；pytest 42 passed、10 skipped、1 failed=既存 X11）
- L5 | platforms/linux/hotkey_listener.py | _parse_hotkey 对分段 strip+lower 并归一化别名（control→ctrl、win/meta/cmd→super、escape→esc、return→enter）；竞态部分已由 M7 覆盖 | 通过（py_compile OK；pytest 42 passed、10 skipped、1 failed=既存 X11）
- L4 | platforms/linux/window_manager.py | getClientList() 加 or [] 防 None；_get_window_title 在 _NET_WM_NAME 为空时回退 window.get_wm_name()；get_topmost_windows 删除无标题跳过逻辑（置顶窗口即使无标题也保留） | 通过（py_compile OK；pytest 42 passed、10 skipped、1 failed=既存 X11）
- M8 | platforms/macos/window_manager.py | _get_window_info 改为返回同 PID 中 kCGWindowLayer 最小（最接近普通窗口）的那个，不再取第一个；get_topmost_windows 过滤 level>=25 的系统层、按 pid 去重 | 通过（py_compile OK；pytest 42 passed、10 skipped、1 failed=既存 X11）
- M7 | platforms/macos/hotkey_listener.py + platforms/linux/hotkey_listener.py | _on_press/_on_release 加 self._lock 保护状态读写（_on_press 在锁内判断触发并记 triggered，锁外再启动回调线程；macOS 的 cmd 清理逻辑也在同一锁内） | 通过（py_compile OK；pytest 42 passed、10 skipped、1 failed=既存 X11）
- M6 | platforms/macos/hotkey_listener.py | _on_release 检测到 cmd 释放时清理 _pressed_keys 中的非修饰键（修 Cmd+字母丢 release 导致按键卡死、单按 Ctrl 误触发） | 通过（py_compile OK；pytest 42 passed、10 skipped、1 failed=既存 X11）
- U3 | ui/hotkey_dialog.py | on_key_press 放行单个字母/数字键（len==1 且 isalnum）与 super/meta 键（super_l/super_r/meta_l/meta_r → super）；停止条件改为仅当录到至少一个非修饰键时才停（三键组合可完整录入）；on_key_release 同步改为仅当已有非修饰键时松开才停 | 通过（py_compile OK；pytest 42 passed、10 skipped、1 failed=既存 X11）
- U2 | ui/hotkey_dialog.py + ui/dialog_runner.py | show_hotkey_dialog 增加 parent 参数；parent 为 None 时显式建隐藏根窗口当父窗口、结束后销毁；parent 给定时用 Toplevel(parent) 并 transient(parent)；dialog_runner 的 hotkey 模式把已有 root 传为 parent，避免双根窗口 | 通过（py_compile OK；pytest 42 passed、10 skipped、1 failed=既存 X11）
- U1 | ui/dialog_runner.py（新增）+ ui/tray_app.py + ui/settings_window.py | Tk 界面改走独立子进程（dialog_runner，子进程自带主线程，跨平台不再崩溃）；tray_app 的 _show_settings/_show_hotkey_settings 改用 subprocess.run 调 dialog_runner 并解析 stdout JSON；settings_window 的 change_hotkey 回调加 tray is not None 保护；subprocess.run 加 cwd=ROOT_DIR 保证模块可找到 | 通过（py_compile OK；dialog_runner 无参数/非法模式均 exit 1；pytest 42 passed、10 skipped、1 failed=既存 X11）
- W3 | platforms/windows/hotkey_listener.py | _listen_loop 在 with self._lock 块内先检查 _stop_event.is_set()，已停止则直接 return 不注册（修 start 后立刻 stop 导致钩子残留） | 通过（py_compile OK；pytest 42 passed、10 skipped、1 failed=既存 X11）
- W2 | main.py | on_clear_all 改为逐个 hwnd 调 set_topmost 并 try/except PermissionError 包裹；只对成功窗口调 state.remove_hwnd 并计数；count>0 时才通知和记日志（不再无条件清空状态；不再调 clear_all_topmost） | 通过（py_compile OK；pytest 42 passed、10 skipped、1 failed=既存 X11）
- W1 | platforms/base.py + main.py + tests/test_window_manager.py | toggle_topmost 在 set_topmost 返回 False 时返回 None（改 Optional[bool]）；main.py 里 new_state 为 None 时直接 return，不更新状态、不通知；测试 Mock 的 set_topmost 改为返回 True 以符合接口约定（原为 pass 返回 None） | 通过（py_compile OK；pytest 42 passed、10 skipped、1 failed=既存 X11）
- L3 | platforms/linux/hotkey_listener.py | _key_to_name 删除错误的 96-105/vk==32 映射；char 仅可打印 ASCII 时直接用，控制字符（1-26）还原为 chr(ord+96)，vk 在 0x20-0x7e 时直接 chr(vk).lower()（修 Ctrl+字母变控制字符导致快捷键失效） | 通过（py_compile OK；pytest 42 passed、10 skipped、1 failed=既存 X11）
- L2 | platforms/linux/window_manager.py | 加 threading.RLock，所有 X11/EWMH 操作（get_foreground_window/is_topmost/set_topmost/get_topmost_windows）包在 with self._lock 内；__del__ 关 display 时也加锁保护 | 通过（py_compile OK；pytest 42 passed、10 skipped、1 failed=既存 X11）
- L1 | platforms/linux/window_manager.py | 三处 getWmState 改用 str=True 并直接判断 '_NET_WM_STATE_ABOVE' in states（原取 state[1] 是错的，ewmh 返回一维整数列表，导致 is_topmost 永远 False）；setWmState 调用方式未改 | 通过（py_compile OK；pytest 42 passed、10 skipped、1 failed=既存 X11）
- M5 | platforms/macos/hotkey_listener.py | 已由 M4 的修复覆盖：错误的 vk 96-105 算术映射与 vk==32 映射已删除，改用标准 macOS kVK 字典（space=49，F1=122、F2=120、F3=99、F4=118、F5=96、F6=97、F7=98、F8=100、F9=101、F10=109、F11=103、F12=111）；grep 确认旧映射已无残留 | 通过（与 M4 同批验证；pytest 42 passed、10 skipped、1 failed=既存 X11）
- M4 | platforms/macos/hotkey_listener.py | _key_to_name 加 macOS 虚拟键码字典 _MACOS_VK_MAP；char 仅在可打印 ASCII（32<=ord<127）时直接用，控制字符/特殊字符改走 vk 查表（修 Option/Ctrl+字母变特殊字符导致组合键失效） | 通过（py_compile OK；pytest 42 passed、10 skipped、1 failed=既存 X11）
- M3 | platforms/macos/window_manager.py | CGWindowListCopyWindowInfo 改用标准常量 kCGWindowListOptionOnScreenOnly|kCGWindowListExcludeDesktopElements（原 0x100 非法位），两处调用加 window_list 判空 | 通过（py_compile OK；pytest 42 passed、10 skipped、1 failed=既存 X11）
- M2 | platforms/macos/window_manager.py | CGWindowLevelForKey 改传 kCGFloatingWindowLevelKey（原传 level 值 3 导致阈值 -20、所有窗口误判已置顶） | 通过（py_compile OK；pytest 42 passed、10 skipped、1 failed=既存 X11）
- M1 | platforms/macos/window_manager.py | set_topmost 改为诚实返回 False 并记平台限制日志（Gemini 确认公有 API 做不到跨进程改层级）；删除未再使用的 NSRunningApplication/NSApplicationActivationPolicyRegular 导入 | 通过（py_compile OK；pytest 42 passed、10 skipped、1 failed=既存 X11）
