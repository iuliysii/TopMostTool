# 📌 TopMost Tool

[English](README_EN.md) | 简体中文

<div align="center">

**一个轻量的窗口置顶工具（Windows / Linux）**

按一个快捷键，让任意窗口始终显示在最前面

[![Python](https://img.shields.io/badge/Python-3.10%2B-blue?logo=python)](https://www.python.org/)
[![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20Linux-blue)](https://github.com/iuliysii/TopMostTool)
[![License](https://img.shields.io/badge/License-MIT-green)](LICENSE)
[![Release](https://img.shields.io/github/v/release/iuliysii/TopMostTool?color=orange)](https://github.com/iuliysii/TopMostTool/releases)
[![CI](https://github.com/iuliysii/TopMostTool/actions/workflows/ci.yml/badge.svg)](https://github.com/iuliysii/TopMostTool/actions/workflows/ci.yml)
[![Downloads](https://img.shields.io/github/downloads/iuliysii/TopMostTool/total?color=blue)](https://github.com/iuliysii/TopMostTool/releases)

[📥 下载](#-下载) · [🚀 快速上手](#-快速上手) · [⚙️ 配置](#️-配置) · [🌍 多语言](#-多语言) · [🔧 技术栈](#-技术栈) · [🤝 贡献](#-贡献)

</div>

---

## ✨ 功能

- **🔑 全局快捷键** — 按 `Ctrl+Space` 立即置顶 / 取消置顶当前焦点窗口
- **📋 托盘菜单** — 右键查看所有已置顶窗口，单独或批量取消
- **🔄 一键清除** — 菜单中一键取消全部置顶
- **🚀 开机自启** — 仅 Windows：写入注册表，开机自动常驻后台
- **🌍 多语言支持** — 支持中文 / English，实时切换
- **💻 平台** — Windows、Linux（X11）完整支持；macOS 因公有 API 不支持跨进程置顶其他应用窗口，**无法置顶**，仅能启动托盘与检测窗口层级
- **⚙️ 设置界面** — 图形化设置窗口，快捷键录制
- **🪶 轻量无感** — 常驻系统托盘，内存占用 < 30MB

---

## 📥 下载

### 方式一：直接下载可执行文件

前往 [Releases](https://github.com/iuliysii/TopMostTool/releases) 页面下载对应平台的版本：

| 平台 | 文件 | 说明 |
|------|------|------|
| Windows | `TopMostTool-Windows.exe` | 单文件，无需安装 |
| macOS | `TopMostTool-macOS` | ⚠️ 无法置顶（公有 API 限制），不建议下载 |
| Linux | `TopMostTool-Linux` | 可执行文件 |

### 方式二：从源码运行

```bash
# 克隆仓库
git clone https://github.com/iuliysii/TopMostTool.git
cd TopMostTool

# 安装依赖
pip install -r requirements.txt

# 运行
python main.py
```

> ⚠️ **Windows**: 需要以管理员身份运行（全局快捷键钩子需要管理员权限）
> 
> ⚠️ **macOS**: 公有 API 不支持跨进程修改其他应用窗口层级，本工具在 macOS 上**不能置顶**（按快捷键会收到失败通知），请勿期待置顶功能
> 
> ⚠️ **Linux**: 需要 X11 环境，不支持 Wayland

---

## 🚀 快速上手

### Windows

```bash
# 下载 TopMostTool-Windows.exe，右键 → 以管理员身份运行
```

### macOS

```bash
# 安装依赖
pip install -r requirements.txt

# 运行
python main.py
```

### Linux

```bash
# 安装系统依赖 (Ubuntu/Debian)
sudo apt install libx11-dev libxext-dev python3-gi gir1.2-gtk-3.0 gir1.2-ayatanaappindicator3-0.1

# 安装 Python 依赖
pip install -r requirements.txt

# 运行
python main.py
```

---

## 🎮 使用方法

| 操作 | 效果 |
|------|------|
| 点击任意窗口（使其获得焦点） | 选中目标窗口 |
| 按 `Ctrl+Space` | 置顶 / 取消置顶该窗口 |
| 右键托盘图标 | 查看已置顶窗口列表 |
| 托盘菜单 → 取消全部置顶 | 一键清除所有置顶 |
| 托盘菜单 → 设置 | 打开设置窗口 |
| 托盘菜单 → 语言 | 切换中文 / English |
| 托盘菜单 → 开机自启 | 开启 / 关闭开机自启 (Windows) |
| 托盘菜单 → 退出 | 退出程序并清除所有置顶 |

---

## ⚙️ 配置

源码运行时配置文件位于 `config/config.json`，可直接编辑。打包后的可执行文件把配置写到每用户目录：Windows 为 `%APPDATA%\TopMostTool\config.json`，Linux / macOS 为 `$XDG_CONFIG_HOME/topmost-tool/config.json`（未设置 `XDG_CONFIG_HOME` 时为 `~/.config/topmost-tool/config.json`）。若新路径还没有配置、而旧版曾把 `config.json` 放在可执行文件旁边，启动时会尽力迁移。通过 `pip` 安装时（以及源码目录下手动删除 `config/config.json` 后），无现成 `config.json` 时也会自动将配置写入上述每用户目录。

```json
{
  "hotkey": "ctrl+space",
  "autostart": false,
  "notify_on_topmost": true,
  "language": "zh_CN",
  "version": "1.2.22"
}
```

| 字段 | 说明 | 默认值 |
|------|------|--------|
| `hotkey` | 快捷键，如 `ctrl+f9`、`alt+space` | `ctrl+space` |
| `autostart` | 开机自启 | `false` |
| `notify_on_topmost` | 置顶时显示气泡通知 | `true` |
| `language` | 界面语言 (`zh_CN` / `en`) | `zh_CN` |

修改后重启程序生效。

---

## 🌍 多语言

支持以下语言：

| 语言代码 | 显示名称 |
|----------|----------|
| `zh_CN` | 简体中文 |
| `en` | English |

切换方式：右键托盘图标 → 语言 → 选择语言

---

## 📁 项目结构

```
TopMostTool/
├── core/                      # 核心模块
│   ├── app_state.py           # 全局状态管理
│   ├── i18n.py                # 国际化模块
│   └── logger.py              # 日志配置
├── platforms/                 # 跨平台支持
│   ├── base.py                # 抽象基类
│   ├── windows/               # Windows 实现
│   ├── macos/                 # macOS 实现
│   └── linux/                 # Linux 实现
├── config/                    # 配置管理
├── ui/                        # 用户界面
├── locales/                   # 语言资源
├── tests/                     # 单元测试 (53 个用例)
├── scripts/                   # 打包脚本
└── main.py                    # 程序入口
```

---

## 🔧 技术栈

| 功能 | Windows | macOS | Linux |
|------|---------|-------|-------|
| 窗口管理 | pywin32 | pyobjc（仅检测，不支持置顶） | python-xlib + ewmh |
| 快捷键监听 | keyboard | pynput | pynput |
| 系统托盘 | pystray (Win32) | pystray (Darwin) | pystray (GTK) |
| 开机自启 | 注册表 | 不支持 | 不支持 |

---

## 🔒 权限与安全说明

### Windows
- `keyboard` 库注册全局快捷键钩子需要管理员权限
- `pywin32` 操作部分系统进程窗口需要管理员权限

### macOS
- **不支持置顶**：macOS 公有 API 不允许跨进程修改其他应用的窗口层级，`set_topmost` 恒返回失败并弹出通知；需要置顶请用 Windows / Linux 版

### Linux
- 需要 X11 显示服务器
- 支持 EWMH 规范的窗口管理器 (GNOME, KDE, Xfce, i3wm 等)

### 隐私说明
- 托盘菜单会显示已置顶窗口的标题
- Windows 开机自启通过写入注册表实现
- 本工具不联网，不收集任何数据

---

## 🧪 开发

```bash
# 克隆仓库
git clone https://github.com/iuliysii/TopMostTool.git
cd TopMostTool

# 创建虚拟环境
python -m venv .venv

# 安装依赖
.venv/Scripts/pip install -r requirements.txt  # Windows
.venv/bin/pip install -r requirements.txt      # macOS/Linux

# 运行测试
python -m pytest tests/ -v

# 运行程序
python main.py
```

---

## 🤝 贡献

欢迎贡献代码！请查看 [贡献指南](CONTRIBUTING.md) 了解详情。

---

## 📄 License

[MIT](LICENSE) © 2026 iuliysii

---

## 🙏 致谢

- [pystray](https://github.com/moses-palmer/pystray) - 跨平台系统托盘库
- [pynput](https://github.com/moses-palmer/pynput) - 跨平台输入设备控制
- [python-xlib](https://github.com/python-xlib/python-xlib) - X11 Python 绑定
- [ewmh](https://github.com/parkouss/pyewmh) - EWMH 实现
