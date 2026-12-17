#!/usr/bin/env bash
# 打包成单文件可执行程序 dist/split-route（自带 Python 和 Qt）。
#   ./build.sh              只打包
#   ./build.sh --install    打包并安装到 ~/.local/bin 和应用菜单
#   ./build.sh --uninstall  卸载（配置保留在 ~/.config/split-route）
set -Eeuo pipefail

cd "$(dirname -- "${BASH_SOURCE[0]}")"

APP=split-route
BIN="$HOME/.local/bin/$APP"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
DESKTOP="$DATA/applications/local.SplitRoute.desktop"  # 这两个由程序自己登记，见 split_route/desktop.py
ICON="$DATA/icons/hicolor/scalable/apps/local.SplitRoute.svg"
AUTOSTART="${XDG_CONFIG_HOME:-$HOME/.config}/autostart/local.SplitRoute.desktop"  # 界面里的“开机自动启动”

case "${1:-}" in
    "" | --install) ;;
    --uninstall)
        rm -f "$BIN" "$DESKTOP" "$ICON" "$AUTOSTART"
        update-desktop-database "$(dirname "$DESKTOP")" 2>/dev/null || true
        echo "已卸载（配置保留在 ~/.config/$APP）"
        exit 0
        ;;
    *)
        sed -n '2,5s/^# \{0,1\}//p' "$0" >&2
        exit 2
        ;;
esac

if ! command -v uv >/dev/null 2>&1; then
    echo "错误：未找到 uv，请先安装 uv：https://docs.astral.sh/uv/" >&2
    exit 1
fi

echo "正在安装或更新构建依赖……"
uv sync --quiet --group build

echo "正在打包 $APP……"
LC_ALL=C.UTF-8 uv run --group build python -m PyInstaller --noconfirm --clean --log-level WARN \
    --distpath dist --workpath build "$APP.spec"
echo "已生成：dist/$APP（$(du -h "dist/$APP" | cut -f1)）"
# 文件管理器里给打包出的程序也显示应用图标（GIO 元数据按路径存在本机，不改应用菜单）
gio set -t string "dist/$APP" metadata::custom-icon "file://$PWD/assets/icon.svg" 2>/dev/null || true

if [ "${1:-}" = "--install" ]; then
    mkdir -p "$(dirname "$BIN")"
    install -m 755 "dist/$APP" "$BIN"
    # 菜单条目、图标和文件管理器里的图标由程序自己登记；以后每次启动还会再登记一次
    "$BIN" --install >/dev/null
    echo "已安装：$BIN"
    echo "应用菜单：$DESKTOP"
    echo "图标：$ICON"
fi
