#!/bin/bash
set -euo pipefail
# Linux 打包脚本
# 使用 PyInstaller 创建 Linux 可执行文件

# 设置变量
APP_NAME="TopMostTool"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"
DIST_DIR="${PROJECT_DIR}/dist"
BUILD_DIR="${PROJECT_DIR}/build"

echo "=========================================="
echo "  TopMost Tool - Linux 打包脚本"
echo "=========================================="

# 检查 Python
if ! command -v python3 &> /dev/null; then
    echo "错误: 未找到 Python 3"
    exit 1
fi

# 检查是否在 Linux 上运行
if [[ "$(uname)" != "Linux" ]]; then
    echo "警告: 此脚本设计用于 Linux 系统"
fi

# 检查 X11
if ! command -v xdpyinfo &> /dev/null; then
    echo "警告: 未检测到 X11 环境"
    echo "请确保已安装 X11 开发库:"
    echo "  Ubuntu/Debian: sudo apt install libx11-dev libxext-dev"
    echo "  Fedora/RHEL:   sudo dnf install libX11-devel libXext-devel"
fi

# GTK/AppIndicator 托盘后端依赖发行版 PyGObject 与 typelib，需让打包解释器能 import gi
if ! python3 -c "import gi; gi.require_version('Gtk', '3.0'); from gi.repository import Gtk" >/dev/null 2>&1; then
    echo "错误: 当前 python3 无法导入 gi / Gtk 3.0"
    echo "请安装: sudo apt install python3-gi gir1.2-gtk-3.0 gir1.2-ayatanaappindicator3-0.1 python3-venv"
    exit 1
fi

VENV_DIR="${PROJECT_DIR}/.venv-linux-build"
PYTHON_BIN="${VENV_DIR}/bin/python"
PIP_BIN="${VENV_DIR}/bin/pip"
PYINSTALLER_BIN="${VENV_DIR}/bin/pyinstaller"

# 安装依赖
echo ""
echo "[1/4] 安装依赖..."
python3 -m venv --system-site-packages "${VENV_DIR}"
"${PIP_BIN}" install -r "${PROJECT_DIR}/requirements.txt"
"${PYTHON_BIN}" -c "import gi; gi.require_version('Gtk', '3.0'); from gi.repository import Gtk"

# 安装 PyInstaller
echo ""
echo "[2/4] 安装 PyInstaller..."
"${PIP_BIN}" install pyinstaller

# 清理旧构建
echo ""
echo "[3/4] 清理旧构建..."
rm -rf "${BUILD_DIR}"
rm -rf "${DIST_DIR}"

# 构建
echo ""
echo "[4/4] 构建可执行文件..."
cd "${PROJECT_DIR}"

"${PYINSTALLER_BIN}" \
    --noconsole \
    --onefile \
    --name "${APP_NAME}" \
    --hidden-import pystray._gtk \
    --hidden-import pystray._appindicator \
    --hidden-import pynput.keyboard._xorg \
    --hidden-import gi \
    --hidden-import gi.repository.Gtk \
    --hidden-import gi.repository.GLib \
    --hidden-import gi.repository.GObject \
    --hidden-import gi.repository.Gdk \
    --hidden-import gi.repository.AyatanaAppIndicator3 \
    --add-data "locales:locales" \
    --add-data "assets:assets" \
    main.py

TOC_FILE="${BUILD_DIR}/${APP_NAME}/PYZ-00.toc"
if [[ ! -f "${TOC_FILE}" ]] || ! grep -Eq "gi\\.repository|'gi'" "${TOC_FILE}"; then
    echo "错误: PyInstaller 产物未包含 gi / gi.repository，Linux 托盘后端会缺失"
    exit 1
fi

# 检查结果
if [[ -f "${DIST_DIR}/${APP_NAME}" ]]; then
    echo ""
    echo "=========================================="
    echo "  ✅ 打包成功!"
    echo "=========================================="
    echo ""
    echo "可执行文件位置: ${DIST_DIR}/${APP_NAME}"
    echo ""
    echo "使用方法:"
    echo "  chmod +x ${DIST_DIR}/${APP_NAME}"
    echo "  ./${DIST_DIR}/${APP_NAME}"
    echo ""
    echo "安装到系统 (可选):"
    echo "  sudo cp ${DIST_DIR}/${APP_NAME} /usr/local/bin/topmost-tool"
    echo ""
else
    echo ""
    echo "=========================================="
    echo "  ❌ 打包失败"
    echo "=========================================="
    exit 1
fi
