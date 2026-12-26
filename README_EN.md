# 📌 TopMost Tool

English | [简体中文](README.md)

<div align="center">

**A lightweight Windows/Linux window pinning tool**

Pin any window to stay on top with a single hotkey

[![Python](https://img.shields.io/badge/Python-3.10%2B-blue?logo=python)](https://www.python.org/)
[![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20Linux-blue)](https://github.com/iuliysii/TopMostTool)
[![License](https://img.shields.io/badge/License-MIT-green)](LICENSE)
[![Release](https://img.shields.io/github/v/release/iuliysii/TopMostTool?color=orange)](https://github.com/iuliysii/TopMostTool/releases)
[![CI](https://github.com/iuliysii/TopMostTool/actions/workflows/ci.yml/badge.svg)](https://github.com/iuliysii/TopMostTool/actions/workflows/ci.yml)
[![Downloads](https://img.shields.io/github/downloads/iuliysii/TopMostTool/total?color=blue)](https://github.com/iuliysii/TopMostTool/releases)

[📥 Download](#-download) · [🚀 Quick Start](#-quick-start) · [⚙️ Configuration](#️-configuration) · [🌍 Multilingual](#-multilingual) · [🔧 Tech Stack](#-tech-stack) · [🤝 Contributing](#-contributing)

</div>

---

## ✨ Features

- **🔑 Global Hotkey** — Press `Ctrl+Space` to pin/unpin the focused window instantly
- **📋 System Tray Menu** — Right-click to view all pinned windows, unpin individually or in batch
- **🔄 One-Click Clear** — Unpin all windows from the menu
- **🚀 Auto-start** — Automatically start on boot (Windows)
- **🌍 Multilingual Support** — Supports Chinese / English, switch in real-time
- **💻 Platforms** — Full support on Windows and Linux (X11); macOS public APIs cannot pin other apps' windows, so **pinning does not work on macOS** (tray/detection only)
- **⚙️ Settings GUI** — Graphical settings window with hotkey recording
- **🪶 Lightweight** — Stays in system tray, uses < 30MB memory

---

## 📥 Download

### Option 1: Download Executable

Visit the [Releases](https://github.com/iuliysii/TopMostTool/releases) page to download for your platform:

| Platform | File | Description |
|----------|------|-------------|
| Windows | `TopMostTool-Windows.exe` | Single file, no installation |
| macOS | `TopMostTool-macOS` | ⚠️ Cannot pin windows (public API limit), not recommended |
| Linux | `TopMostTool-Linux` | Executable |

### Option 2: Run from Source

```bash
# Clone repository
git clone https://github.com/iuliysii/TopMostTool.git
cd TopMostTool

# Install dependencies
pip install -r requirements.txt

# Run
python main.py
```

> ⚠️ **Windows**: Run as Administrator (global hotkey hook requires admin rights)
> 
> ⚠️ **macOS**: Public APIs do not allow changing other apps' window levels; this tool **cannot pin windows on macOS** (the hotkey shows a failure notification)
> 
> ⚠️ **Linux**: Requires X11, Wayland not supported

---

## 🚀 Quick Start

### Windows

```bash
# Download TopMostTool-Windows.exe, right-click → Run as Administrator
```

### macOS

```bash
# Install dependencies
pip install -r requirements.txt

# Run
python main.py
```

### Linux

```bash
# Install system dependencies (Ubuntu/Debian)
sudo apt install libx11-dev libxext-dev python3-gi gir1.2-gtk-3.0 gir1.2-ayatanaappindicator3-0.1

# Install Python dependencies
pip install -r requirements.txt

# Run
python main.py
```

---

## 🎮 Usage

| Action | Effect |
|--------|--------|
| Click any window (to focus it) | Select target window |
| Press `Ctrl+Space` | Pin/unpin the window |
| Right-click tray icon | View pinned windows list |
| Tray menu → Unpin All | Clear all pinned windows |
| Tray menu → Settings | Open settings window |
| Tray menu → Language | Switch Chinese / English |
| Tray menu → Auto-start | Enable/disable auto-start (Windows) |
| Tray menu → Exit | Exit and unpin all windows |

---

## ⚙️ Configuration

When running from source, the configuration file is `config/config.json`. Frozen executables store it in a per-user directory: `%APPDATA%\TopMostTool\config.json` on Windows, and `$XDG_CONFIG_HOME/topmost-tool/config.json` on Linux / macOS (`~/.config/topmost-tool/config.json` when `XDG_CONFIG_HOME` is unset). If the new file does not exist yet and an older build left `config.json` next to the executable, startup copies it over on a best-effort basis. When installed via `pip` (or if you manually remove `config/config.json` in a source checkout), configuration also falls back to the same per-user directory whenever no existing `config.json` is present.

```json
{
  "hotkey": "ctrl+space",
  "autostart": false,
  "notify_on_topmost": true,
  "language": "en",
  "version": "1.2.22"
}
```

| Field | Description | Default |
|-------|-------------|---------|
| `hotkey` | Hotkey, e.g., `ctrl+f9`, `alt+space` | `ctrl+space` |
| `autostart` | Auto-start on boot | `false` |
| `notify_on_topmost` | Show notification when pinning | `true` |
| `language` | UI language (`zh_CN` / `en`) | `en` |

Changes take effect after restart.

---

## 🌍 Multilingual

Supported languages:

| Code | Language |
|------|----------|
| `zh_CN` | Simplified Chinese |
| `en` | English |

Switch: Right-click tray icon → Language → Select language

---

## 📁 Project Structure

```
TopMostTool/
├── core/                      # Core modules
│   ├── app_state.py           # Global state management
│   ├── i18n.py                # Internationalization
│   └── logger.py              # Logging configuration
├── platforms/                 # Windows/Linux support
│   ├── base.py                # Abstract base class
│   ├── windows/               # Windows implementation
│   ├── macos/                 # macOS implementation
│   └── linux/                 # Linux implementation
├── config/                    # Configuration management
├── ui/                        # User interface
├── locales/                   # Language resources
├── tests/                     # Unit tests (53 cases)
├── scripts/                   # Build scripts
└── main.py                    # Entry point
```

---

## 🔧 Tech Stack

| Feature | Windows | macOS | Linux |
|---------|---------|-------|-------|
| Window Management | pywin32 | pyobjc (detection only, pinning unsupported) | python-xlib + ewmh |
| Hotkey Listener | keyboard | pynput | pynput |
| System Tray | pystray (Win32) | pystray (Darwin) | pystray (GTK) |
| Auto-start | Registry | Unsupported | Unsupported |

---

## 🔒 Permissions & Security

### Windows
- `keyboard` library requires admin rights for global hotkey hook
- `pywin32` requires admin rights to manipulate some system process windows

### macOS
- **Pinning unsupported**: macOS public APIs do not allow cross-process window-level changes; `set_topmost` always fails with a notification. Use the Windows/Linux build for pinning.

### Linux
- Requires X11 display server
- Supports EWMH-compliant window managers (GNOME, KDE, Xfce, i3wm, etc.)

### Privacy
- Tray menu displays titles of pinned windows
- Windows auto-start implemented via registry
- This tool does not connect to the internet or collect any data

---

## 🧪 Development

```bash
# Clone repository
git clone https://github.com/iuliysii/TopMostTool.git
cd TopMostTool

# Create virtual environment
python -m venv .venv

# Install dependencies
.venv/Scripts/pip install -r requirements.txt  # Windows
.venv/bin/pip install -r requirements.txt      # macOS/Linux

# Run tests
python -m pytest tests/ -v

# Run application
python main.py
```

---

## 🤝 Contributing

Contributions are welcome! Please see [Contributing Guide](CONTRIBUTING.md) for details.

---

## 📄 License

[MIT](LICENSE) © 2026 iuliysii

---

## 🙏 Acknowledgments

- [pystray](https://github.com/moses-palmer/pystray) - Windows/Linux system tray library
- [pynput](https://github.com/moses-palmer/pynput) - Windows/Linux input device control
- [python-xlib](https://github.com/python-xlib/python-xlib) - X11 Python bindings
- [ewmh](https://github.com/parkouss/pyewmh) - EWMH implementation
