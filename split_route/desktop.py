"""应用菜单条目和图标的登记。

Linux 的可执行文件没有内嵌图标（PyInstaller 的 --icon 只对 Windows、macOS 有效），
应用菜单、Dock 和任务栏的图标来自用户目录里的两个文件：

  ~/.local/share/applications/local.SplitRoute.desktop          菜单条目
  ~/.local/share/icons/hicolor/scalable/apps/local.SplitRoute.svg  图标

条目里的 StartupWMClass 与窗口的 app_id（QApplication.setDesktopFileName）一致，
桌面才能把窗口对应到这个条目、显示它的图标。

打包后的程序每次启动都登记一次：内容没变就不写盘；程序换了位置，条目跟着指过去；
拷到别的电脑上，第一次启动就有图标。另外用 GIO 元数据给可执行文件设上同一个图标，
文件管理器里显示的也是它。只写用户目录，不需要管理员权限。
"""

import os
import subprocess
import sys
from pathlib import Path

from . import autostart

DESKTOP_ID = autostart.DESKTOP_ID
DATA_HOME = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
DESKTOP_PATH = DATA_HOME / "applications" / f"{DESKTOP_ID}.desktop"
ICON_PATH = DATA_HOME / "icons" / "hicolor" / "scalable" / "apps" / f"{DESKTOP_ID}.svg"


def bundled_icon() -> Path:
    """随程序带的图标：打包后解压在 sys._MEIPASS，开发时在项目根目录。"""
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return root / "assets" / "icon.svg"


def desktop_entry(cmd: list) -> str:
    return "\n".join([
        "[Desktop Entry]",
        "Type=Application",
        "Name=分流路由",
        "Comment=配置 WiFi 分流并查看域名的网络出口",
        f"Exec={autostart.exec_line(cmd)}",
        f"Icon={DESKTOP_ID}",
        "Terminal=false",
        "Categories=Network;Utility;",
        f"StartupWMClass={DESKTOP_ID}",
        "",
    ])


def _write_if_changed(path: Path, data: bytes, mode: int = 0o644) -> bool:
    try:
        if path.read_bytes() == data:
            return False
    except OSError:
        pass
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    tmp.chmod(mode)
    tmp.replace(path)
    return True


def _run(args: list) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None


def _update_database(directory: Path) -> None:
    _run(["update-desktop-database", str(directory)])


def set_file_icon(path: str, icon: Path) -> bool:
    """文件管理器里给可执行文件显示这个图标（GIO 元数据 metadata::custom-icon）。
    元数据存在本机用户的 gvfs 数据库里，不随文件走。没有 gio 或设置失败就算了。
    返回是否有改动。"""
    want = icon.as_uri()
    cur = _run(["gio", "info", "-a", "metadata::custom-icon", path])
    if cur is None or cur.returncode != 0 or want in cur.stdout:
        return False
    done = _run(["gio", "set", "-t", "string", path, "metadata::custom-icon", want])
    return done is not None and done.returncode == 0


def install(cmd: list | None = None, desktop_path: Path = DESKTOP_PATH,
            icon_path: Path = ICON_PATH, source: Path | None = None) -> bool:
    """登记菜单条目和图标，让它们指向当前这份程序。返回是否有改动。"""
    cmd = cmd or autostart.command()
    changed = _write_if_changed(icon_path, (source or bundled_icon()).read_bytes())
    if _write_if_changed(desktop_path, desktop_entry(cmd).encode()):
        _update_database(desktop_path.parent)
        changed = True
    if getattr(sys, "frozen", False):
        changed = set_file_icon(cmd[0], icon_path) or changed
    return changed
