# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.2.27] - 2027-01-02

### Fixed
- 修复 `validate_hotkey` 放行含空段快捷键（如 `alt++t`、`alt+t+`、`+alt+t`）的问题，按 `+` 拆分后任一段去空白为空即拒绝。

## [1.2.26] - 2027-01-01

### Fixed
- 修复 Linux（Xorg）下右 Super/Win 键（pynput 上报 `Key.cmd_r`）未映射为 `super`，导致 `super`/`win`/`cmd` 快捷键无法触发的问题。

## [1.2.25] - 2026-12-31

### Fixed
- 修复 `config/config_manager.py` 的 `_update_locked` 仅通过 `hasattr(config, key)` 校验配置键导致 `version`、`VALID_HOTKEYS`/`VALID_LANGUAGES` 等 `ClassVar` 乃至方法名被当作可更新配置项的问题：新增 `AppConfig.writable_fields()` 统一产出可写字段白名单（`hotkey`、`autostart`、`notify_on_topmost`、`language`，与 `from_dict` 及磁盘合并共用同一口径）；白名单外的键一律记录警告、不修改实例属性且返回 `False`，混合调用时合法键照常更新落盘并通知回调，整体仍返回 `False`。

## [1.2.24] - 2026-12-30

### Fixed
- 修复批量取消置顶及退出清理路径在操作前未逐窗口复核句柄有效性的问题：`main.py` 的 `on_clear_all` 保留开头 `state.prune()` 并在循环内对每个窗口调用 `set_topmost(hwnd, False)` 前即时复核 `is_window_valid(hwnd, pid)`（与 `on_unpin_window` 对齐，从 `state.managed` 取 `pid` 并在 `pid == 0` 时补读）。确认失效（返回 `False`）时仅移除记录、不计失败且不操作；校验抛错或返回 `None`（身份未知）时保留记录、计入失败且不操作；校验通过后再执行取消置顶，避免在校验异常或 `prune` 后句柄被复用时误操作无关窗口。

## [1.2.23] - 2026-12-29

### Fixed
- 将 `win+space`（别名归一同步覆盖 `cmd+space` 与 `super+space`）加入 `config/config_manager.py` 的系统保留快捷键表 `RESERVED_HOTKEYS`，防止录制或配置成全局置顶键后与系统功能冲突（Windows 切换输入法/键盘布局、macOS Spotlight、GNOME 切换输入源）。已将快捷键设为 `win+space`（含 `cmd+space`/`super+space`）的用户在升级后会自动重置为默认快捷键 `ctrl+space`。

## [1.2.22] - 2026-12-26

### Fixed
- 修复 `pip` 安装版配置文件默认落到 `site-packages/config/config.json`、系统级安装目录不可写时设置无法保存的问题：`config/config_manager.py` 的 `_config_path()` 在非打包模式下优先使用已存在的父目录 `config.json` 或 `config/config.json`（保留源码运行和老 `pip` 用户已有配置），两处均不存在时回退到每用户配置目录 `user_config_dir()` 下的 `config.json`。

## [1.2.21] - 2026-12-25

### Fixed
- Windows 多显示器下副屏任务栏类名是 `Shell_SecondaryTrayWnd`，原先只排除主任务栏 `Shell_TrayWnd`，快捷键可能把副屏任务栏置顶且托盘不好取消。现与主任务栏一并排除。
- 退出时若快捷键回调仍在执行，清理完成后回调仍可能把窗口重新置顶。现于停止监听后等待进行中的切换结束，并忽略退出后的新触发。
- 语言文件缺失或损坏时不再把界面键名直接展示给用户，改为回退到默认语言；单条缺失的翻译键也会回退。
- Linux / macOS 快捷键监听 `start()` 与 Windows 一样先走 `validate_hotkey`，非法组合不再静默进入监听。
- Windows 开机自启若仍指向已移动的旧 exe 路径，启动时会把 Run 值刷新为当前可执行文件；路径已正确时不再重复写注册表和配置。
- GitHub Actions：Windows / Ubuntu 测试任务增加 `timeout-minutes: 15`；Linux `apt-get` 增加超时与有限重试，镜像卡住时尽快失败，而不是一直挂起。
- 打包 `--noconsole` 后设置/快捷键对话框子进程在 `sys.stdout is None` 时仍把 JSON 结果写回父进程管道；托盘启动对话框时显式使用 `stdin=DEVNULL`，避免窗口化进程继承无效标准输入。原先 `print()` 会静默丢弃结果，托盘把已关闭的对话框当成打开失败，快捷键修改也不会热更新。
- 配置保存改为每写一次使用独立临时文件并加进程内锁，避免设置子进程与托盘同时落盘时争用 `config.json.tmp` 导致保存失败。读取兼容 UTF-8 BOM；若 `config.json` 是符号链接，写入真实目标并保留链接。Windows 上并发 `os.replace` / 读配置遇到短暂 `WinError 5/32` 或 `EACCES` 时短退避重试，真正无权限时仍失败并清理临时文件。
- 托盘图标、标题、菜单和通知改为串行更新：热键回调线程、菜单工作线程和配置回调不再并发改 `pystray` 状态；macOS 在托盘循环启动后把这些更新派发回主线程。`stop()` 不持有该锁，避免和菜单回调互相等待。
- Linux 在仅有 `WAYLAND_DISPLAY`、没有 `DISPLAY` 时，启动失败会明确说明需要 X11/XWayland，而不再落到 `Bad display name ""` 或导入期 traceback。有 `DISPLAY` 的 XWayland 会话不受影响。
- 模块导入失败时 `_startup_failure` 不再因为 `_hotkey_listener` 尚未赋值而二次抛出 `NameError`，无显示环境也能打出可读错误。
- 第二实例启动时除日志外向终端打印提示，有显示时再弹出说明，避免 `--noconsole` 打包版看起来像点击无响应。
- Windows 热更新快捷键时若注销旧钩子失败，会撤回新钩子并回滚为旧快捷键，避免新旧组合同时生效。启动与热更新也会先走 `validate_hotkey`，与 macOS / Linux 监听器一致。
- 启动失败路径会停止已启动的快捷键监听并关闭窗口管理器（含 Linux X11 Display），避免进程退出前泄漏钩子或显示连接。
- macOS `is_window_valid` 在 `CGWindowListCopyWindowInfo` 返回空列表时改为抛错，不再把查询失败当成窗口已消失。
- Linux `set_topmost` 在轮询 `_NET_WM_STATE` 期间不再长时间持有 X11 锁，避免托盘查询和前台窗口读取被堵住最多约 300 ms。
- 托盘取消置顶时若受管记录的 pid 为 0，会先补读窗口 pid 再做句柄复用校验。
- GitHub Actions：Pull Request 不再排队托管 `macos-15` 任务，避免 runner 15 分钟未分配就被平台取消、从而拖红 PR 检查。`main` 推送、`v*` tag 与 `workflow_dispatch` 仍运行真实 macOS 测试；macOS 代码失败或队列超时仍会使该次运行失败。Windows / Ubuntu 任务继续跑完整 pytest（含 stub 的 macOS 覆盖）。
- Windows 单实例互斥体改用 `use_last_error` 读取 `CreateMutexW` 的 `ERROR_ALREADY_EXISTS`，并声明 64 位句柄类型，避免第二实例检测失效导致两个进程的全局快捷键互相抵消。
- POSIX 单实例锁改到每用户配置目录（失败时回退到带 uid 的临时文件），不再使用全局 `/tmp/topmost-tool.lock`，避免多用户互相挡住启动。
- `toggle_topmost` 改为先走 `query_topmost()`：查询失败返回 `None` 时不再把失败折叠成“未置顶”后误执行置顶。
- Windows / Linux 置顶回读失败时，若设置操作已发出则按成功处理并纳入受管，避免窗口已置顶却无法从托盘取消。
- 窗口有效性查询失败不再当成句柄失效：`prune` 在校验抛错或结果未知时保留受管记录；Windows / Linux / macOS 的 `is_window_valid` 仅在确认窗口消失或 pid 明确不符时返回 `False`。
- Linux 前台窗口排除桌面、面板、通知、启动画面以及本进程窗口，避免快捷键误置顶系统窗口（与 Windows 既有过滤对齐）。
- 快捷键监听启动失败改为走启动失败提示，打包无控制台时不再静默退出。
- 托盘取消单个置顶遇到未预期异常时向用户发送失败通知。
- 快捷键录制对话框松开修饰键时未从已录列表移除，导致先后按下再松开的修饰键与后续主键拼成从未同时按下的错误组合并静默保存。现于录制尚未录到主键时，按 keysym 追踪当前按住的修饰键（左右同名修饰键需全部松开才移除），松开后移除并刷新显示，清空后恢复提示文案。

## [1.2.20] - 2026-12-24

### Fixed
- 托盘切换开机自启遇到非 `PermissionError` 异常时，除记录错误日志外向用户发送强制通知（`notifications.autostart_failed`）并刷新托盘菜单以对齐勾选状态，避免点击后无任何反馈。

## [1.2.19] - 2026-12-23

### Fixed
- Linux CI 在 Ubuntu 26.04 上安装系统依赖失败：`libappindicator3-dev` 拉入的 `libappindicator3-1` 与 `gir1.2-ayatanaappindicator3-0.1` 依赖的 `libayatana-appindicator3-1` 冲突，导致 `Build Linux` 无法产出 `TopMostTool-Linux`。现将 `.github/workflows/ci.yml` 中的 `libappindicator3-dev` 全部改为 `libayatana-appindicator3-dev`，与 GTK/Ayatana typelib 包保持一致。

## [1.2.18] - 2026-12-24

### Fixed
- Linux 置顶/取消置顶在 `ewmh.setWmState` + `flush()` 后立即回读 `_NET_WM_STATE`，窗口管理器异步应用状态时会误判失败。现于约 300 ms 内轮询回读，延迟生效时仍返回成功。
- Linux 发布包补齐 GTK/AppIndicator 托盘后端：CI 与 `scripts/build_linux.sh` 安装 `python3-gi`、`gir1.2-gtk-3.0`、`gir1.2-ayatanaappindicator3-0.1`，用 `--system-site-packages` 虚拟环境让 PyInstaller 能导入 `gi`，并在打包后检查产物包含 `gi`。
- 打包版不再把 `config.json` 写在可执行文件旁边：Windows 使用 `%APPDATA%\TopMostTool`，Linux/macOS 使用 `$XDG_CONFIG_HOME/topmost-tool` 或 `~/.config/topmost-tool`；若新路径尚无配置且旧文件仍在 exe 旁，则尽力迁移，exe 目录只读时不崩溃。
- 托盘对账改为 `query_topmost()`：查询失败返回 `None` 时保留受管记录，不再把查询错误折叠成 `False` 后误删窗口。`is_topmost()` 仍返回 `bool` 以保持兼容。
- 启动阶段导入失败、缺少 `DISPLAY` 等初始化异常改为捕获并给出可读提示；无显示环境时不弹窗、不抛出 PyInstaller 裸 traceback。打包且 `--noconsole` 导致 `stdout` 为空时，日志写入每用户目录下的滚动日志文件。
- 设置/快捷键对话框子进程打开失败时，除记日志外向用户发送强制通知。
- README 更正开机自启为仅 Windows，并写明打包版每用户配置路径。

### Changed
- GitHub Actions：`setup-python@v6`、`upload-artifact@v7`、`download-artifact@v8`；顶层权限改为 `contents: read`，仅 `release` 任务保留 `contents: write`；`release_tag` 校验收紧为 `vX.Y.Z` 并确认远程标签存在；`upload-artifact` 增加 `overwrite: true` 以便同一 run 重跑。`upload-artifact@v7` 仍默认 `archive: true`，`download-artifact@v8` 在 digest 不匹配时失败。

## [1.2.17] - 2026-12-23

### Fixed
- 修复配置跨进程陈旧快照整表覆盖问题（设置窗口子进程打开期间，托盘主进程修改语言/开机自启后，设置窗口保存时将其静默覆盖回旧值）：`config/config_manager.py` 新增私有读盘辅助函数 `_read_disk_config()`，`update()` 在应用本次 `kwargs` 前先重读 `config.json` 并将磁盘最新字段合并入缓存（未涉及字段以磁盘为准，本次 `kwargs` 涉及字段以 `kwargs` 为准；文件缺失、JSON 损坏或读失败时保持现有缓存行为不崩溃；无须落盘时缓存亦同步磁盘最新值；落盘失败回滚到合并后的更新前状态，坏值仍按原规则拒绝并返回 `False`）。补充跨进程配置更新回归测试。

## [1.2.16] - 2026-12-22

### Fixed
- 修复 Windows 前台窗口无过滤导致快捷键可摘掉任务栏/桌面等系统窗口置顶且无恢复入口的问题：`platforms/windows/window_manager.py` 新增私有判定辅助方法 `_excluded_window_reason`（与 `get_topmost_windows` 共用排除口径，不改变枚举现有行为），`get_foreground_window` 命中系统窗口类名（`Shell_TrayWnd`、`Progman`、`WorkerW`）、本进程窗口或纯工具窗口（`WS_EX_TOOLWINDOW` 且无 `WS_EX_APPWINDOW`）时返回 `(0, "")` 并记 warning 日志说明原因类别，判定查询异常时保守放行并记日志避免误杀正常窗口；普通应用窗口、无标题窗口及带 `WS_EX_APPWINDOW` 的工具窗口照常返回。补充跨平台 stub 回归测试。
- 清理 `README.md` 与 `README_EN.md` 中已下线的 `show_title_prefix` 配置示例行和说明表格行。

## [1.2.15] - 2026-12-21

### Fixed
- 修复取消置顶与退出清理路径未校验句柄有效性及缺少异常隔离的问题：`main.py` 的 `on_clear_all` 开头先用 `window_manager.is_window_valid` 执行 `state.prune`，失效或已被复用的句柄仅移除记录不调用 `set_topmost`，循环内改为逐窗口捕获 `Exception` 计数并继续清理其余窗口、沿用既有 `unpin_failed` / `unpin_failed_count` 失败通知语义；`on_unpin_window` 动作前先按受管 `(hwnd, pid)` 做单句柄有效性校验（失效仅删记录不操作，校验抛异常时保守处理、既不误删也不误操作）。
- 修复退出清理顺序与托盘停止兜底问题：`main.py` 的 `on_quit` 改为先停 `_hotkey_listener` 再执行 `on_clear_all` 与 `_window_manager.close()`（并逐段异常隔离），避免清理期间新触发快捷键产生孤儿置顶窗口；`ui/tray_app.py` 的 `_on_quit_click` 使用 `try/except/finally` 确保即使退出回调抛异常仍会调用 `icon.stop()`。补充取消置顶与退出清理安全性回归测试。

## [1.2.14] - 2026-12-20

### Fixed
- 修复托盘「已置顶窗口」子菜单与 `managed` 受管状态不一致的问题：`ui/tray_app.py` 的 `_generate_topmost_submenu` 在 `prune` 之后新增对每个受管 `hwnd` 的 `is_topmost` 对账，明确返回 `False` 时从 `state` 移除并触发托盘图标状态更新，查询抛异常时保留记录不误删；子菜单改为以对账后剩余的受管窗口为准构建（优先取枚举结果标题，枚举缺失时走现有无标题兜底文案，未受管窗口仍不进菜单），避免被平台枚举过滤的受管窗口无法单独取消置顶或外部取消置顶后状态残留。补充托盘子菜单对账回归测试。

## [1.2.13] - 2026-12-19

### Fixed
- 修复取消置顶失败零反馈、批量取消部分失败误报全部成功的问题：`main.py` 的 `on_unpin_window` 在 `set_topmost(..., False)` 返回 `False` 时补发失败通知（`notifications.unpin_failed`）并保留 `managed` 记录；`on_clear_all` 统计失败数量（含 `False` 与 `PermissionError`），有失败时发失败通知（`notifications.unpin_failed` / `notifications.unpin_failed_count`）而不再误报 `all_unpinned`，全成功时保持原 `all_unpinned` 通知。
- 修复关闭「置顶时显示气泡通知」（`notify_on_topmost=False`）时把错误类通知一并吞掉的问题：`ui/tray_app.py` 的 `TrayApp.notify` 新增 `force=False` 参数，`force=True` 时不受 `notify_on_topmost` 开关拦截；`main.py` 与 `ui/tray_app.py` 所有错误类通知调用点（权限不足、macOS 不支持、置顶/取消置顶失败、快捷键更新失败、配置保存失败）均传 `force=True`，成功类通知（`pinned`、`unpinned`、`all_unpinned`）保持受开关控制。补充取消置顶失败反馈与通知开关回归测试。

## [1.2.12] - 2026-12-18

### Fixed
- 修复 Windows 上注册 `super`/`meta` 快捷键直接抛 `ValueError` 的问题：配置校验与 Linux/macOS 监听器均支持 `super`/`meta`，但 `platforms/windows/hotkey_listener.py` 此前将快捷键原样传给 `keyboard.add_hotkey`，而 `keyboard` 库在 Windows 上不识别 `super`/`meta`。现新增纯函数 `_normalize_hotkey` 在 `start()` 与 `update_hotkey()` 中逐段去空白、转小写并将 `super`/`meta` 归一为 `win`（保持 `update_hotkey` 新旧比较与失败回滚语义不变），并补充跨平台 stub 回归测试。

## [1.2.11] - 2026-12-17

### Fixed
- 修复 macOS Python 3.12 CI 中回调线程 teardown 与 GC 交错导致进程 abort 的问题：`platforms/macos/hotkey_listener.py` 与 `platforms/linux/hotkey_listener.py` 在触发回调启动 daemon 线程后此前未保留引用，且 `tests/test_hotkey_listener.py` 仅等待回调执行即继续，未退出的回调线程 teardown 与 GC 交错触发 Fatal Python error。现两平台监听器通过 `self._callback_thread` 保留回调线程强引用（新触发时替换、不阻塞监听回调），测试在等待触发后带超时 `join` 回调线程以确保退出完毕。

## [1.2.10] - 2026-12-17

### Fixed
- 无标题置顶窗口在托盘「已置顶窗口」子菜单中不可见：`platforms/windows/window_manager.py` 与 `platforms/macos/window_manager.py` 的 `get_topmost_windows()` 此前按标题非空过滤，导致空标题可见置顶窗口被丢弃。现移除两处标题过滤（保留可见性、工具窗、任务栏/桌面与自身进程等过滤），并在 `ui/tray_app.py` 对空/纯空白标题使用本地化兜底文案（`tray.untitled_window`，多无标题窗口附带 `#hwnd` 区分）；加窗口枚举与托盘子菜单回归测试。
- 升级后旧配置中的 `version` 字段不刷新：`config/config_manager.py` 的 `AppConfig.from_dict()` 此前保留文件中的旧版本号并随 `save()` 写回，导致设置窗「关于」页长期显示旧版本。现读入时丢弃文件中的 `version`、始终采用当前版本，`to_dict()` 亦写出当前版本；加旧版本配置读入回归测试。

## [1.2.9] - 2026-12-16

### Fixed
- 设置与快捷键对话框打开超过 5 分钟被强制杀掉：`_show_settings`/`_show_hotkey_settings` 的 `subprocess.run` 原设 `timeout=300`，超时后子进程被杀、未保存改动丢失且父进程收不到结果导致监听器不热更新。现去掉超时限制，并增加 `_dialog_lock` 防止重复弹出对话框；加无超时与防重入回归测试。
- 快捷键与语言配置落盘失败被静默吞掉：`main.py` 的 `on_hotkey_change`（含监听失败后的配置回滚分支）及 `ui/tray_app.py` 语言切换均未检查 `config_manager.update()` 返回值，路径不可写时日志仍报成功、重启后静默恢复旧配置。现检查落盘结果，失败时如实记错、通过托盘通知用户保存失败（`settings.save_failed`）并保持运行态与配置一致；加落盘失败回归测试。

## [1.2.6] - 2026-12-15

### Fixed
- 托盘图标永远是手绘简笔画、正式图标从没被用上：`_load_icon` 只找仓库里不存在的 `assets/icon_active.png`/`icon_inactive.png`，每次都走手绘兜底，仓库的 `assets/icon.png` 无任何代码引用；且 CI 三平台 PyInstaller 没带 assets、Windows 没带 `--version-file`（本地打包脚本都有），Release 包里根本没有图标文件、exe 属性也没有版本信息。现回退加载 `icon.png`（未置顶时灰显以保留状态区分），CI 打包与本地脚本对齐；加打包回归断言。

## [1.2.5] - 2026-12-14

### Fixed
- 合法快捷键录不进、触发不了：命名主键（`ctrl+home`/`ctrl+end`/`ctrl+pageup`/`ctrl+insert`/`ctrl+delete`/`ctrl+backspace`/`ctrl+esc` 等）与 `ctrl+shift+数字` 校验都合法，但快捷键对话框录制时 keysym（Home/Prior/exclam 等）不在处理表里被直接丢弃，按了没反应只能取消；且 Linux/macOS 监听器把 Shift+数字排上报的符号字符（`!`/`(`）原样拿去比对，`ctrl+shift+1` 就算写进配置也永远触发不了。现对话框补全 keysym 映射（命名键、Shift+数字、小键盘数字），两平台监听器把符号字符映射回数字；加录制映射与触发回归测试。

## [1.2.4] - 2026-12-13

### Fixed
- 配置保存失败被吞、界面误报「设置已保存」：配置路径不可写时文件没落盘，`update()` 仍返回成功、设置窗无条件报已保存，重启后设置丢失。现 `save()`/`update()` 返回真实落盘结果，失败时回滚内存值且不通知回调，设置窗按结果报成功/失败（新增 `settings.save_failed` 文案）；加落盘失败回归测试。

## [1.2.3] - 2026-12-12

### Fixed
- Linux/macOS 按住修饰键连按第二次不触发：触发后把仍按住的修饰键也清掉，松开主键再按（如 Ctrl 不松再按 Space 取消置顶）被吞。现保留按键状态、用 active 标志挡长按 auto-repeat，任一必需键松开后复位；加按键序列回归测试。
- 保留组合可被别名拼写绕过：`super+l`（锁屏）、`super+d`、`super+tab`、`alt+escape` 等换个拼写就通过校验。现 win/cmd/super 与 escape/esc 归一后查保留表，同键别名叠加（`win+super+l`）也拒绝。

## [1.2.2] - 2026-12-11

### Fixed
- Linux/macOS 上校验通过的快捷键永远触发不了：pynput 上报 `page_up`/`page_down` 而配置用 `pageup`/`pagedown`；macOS 对话框录制 Cmd 得到 `super+…`、预设 `win+t` 与物理键上报的 `cmd` 对不上，`ctrl+escape` 与 `esc` 对不上。现键名对齐，并加回归测试。
- 版本号不一致：`version_info.txt` 的 filevers/prodvers 还停在 1.2.0、macOS 打包脚本 CFBundle 版本停在 1.2.0，现与发布版本统一。

## [1.2.1] - 2026-12-10

### Fixed
- CI 测试步骤带 `|| true`，Windows 上 3 个测试失败被掩盖成绿（1.2.0 变更日志称已去掉，实际未去掉）；现真正去掉，失败即红。
- 3 个 Windows 测试断言过时：快捷键 start 已改同步注册无线程、toggle 失败按约定返回 None，测试改为断言现行契约。

## [1.2.0] - 2026-12-09

### Fixed
- PyPI wheel 缺 `topmost_tool`/`main` 模块与 locales/assets、平台依赖无环境标记，`pip install` 后跑不起来；现已补齐并实测。
- 打包版点设置/快捷键会再启动一个自己（frozen 下 `-m` 被忽略）；改 `--dialog` 参数进程内入口，并加单实例锁防双开快捷键互抵。
- 默认中文对话框全是翻译键名（i18n 未 init）；设置里改快捷键被静默丢弃，现持久化并热更新、失败回滚。
- 配置坏类型崩溃、快捷键校验过宽（`alt+f4`/`ctrl+c` 等保留组合现拒绝）。
- Windows 快捷键注册失败被吞、热更新无回滚；`set_topmost` 假成功改为回读验证。
- 托盘菜单能取消其他软件的置顶、失效 hwnd 不清理可误伤；现只列/只动自己置顶的窗口并按 pid 防句柄复用。
- toggle 无锁无防抖；自启注册表路径未加引号；CI `|| true` 永远绿、测试徽章造假，现去掉并换真实 CI 徽章。
- 三个打包脚本路径/assets/tkinter exclude/版本等问题。

### Changed
- macOS 明确标注**不支持置顶**（公有 API 不允许跨进程修改其他应用窗口层级），按快捷键弹失败通知，不再宣称跨平台置顶。

## [1.1.9] - 2026-12-08

### Fixed
- 修复 macOS / Linux 启动时因 Windows 专用模块导入导致失败的问题，并避免无关配置常量写入 `config.json`。
- 修复多平台窗口置顶、热键处理、窗口枚举、线程安全及托盘设置对话框相关问题。

## [1.1.0] - 2026-01-XX

### Added
- **跨平台支持** - 新增 macOS 和 Linux 平台支持
- **多语言支持** - 支持中文 / English 实时切换
- **设置界面** - 图形化设置窗口 (基于 tkinter)
- **快捷键录制** - 支持直接按下组合键录制新快捷键
- **状态管理** - 使用单例模式管理全局状态
- **单元测试** - 添加 pytest 测试框架和测试用例
- **统一日志** - 添加统一的日志配置模块

### Changed
- 重构为跨平台架构 (`platforms/` 模块)
- 配置管理使用 dataclass 提供类型安全
- 托盘菜单支持动态语言切换
- 优化托盘菜单生成性能

### Fixed
- 修复配置文件损坏时的异常处理
- 修复快捷键监听器的线程安全问题

## [1.0.0] - 2025-12-XX

### Added
- 全局快捷键置顶窗口 (Ctrl+Space)
- 系统托盘菜单
- 已置顶窗口列表显示
- 一键取消全部置顶
- 开机自启功能
- 气泡通知
- 配置文件支持

[1.1.0]: https://github.com/iuliysii/TopMostTool/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/iuliysii/TopMostTool/releases/tag/v1.0.0
