"""开机自动启动：在 XDG autostart 目录放一个桌面项（GNOME、KDE 等桌面通用）。

开关状态以这个文件为准，不写进 config.json，这样在桌面的“启动应用程序”设置里
关掉它，程序这边也会同步。
"""

import os
import sys
from pathlib import Path

DESKTOP_ID = "local.SplitRoute"
HIDDEN_ARG = "--hidden"  # 开机启动时收在托盘里，不弹出窗口
AUTOSTART_PATH = (Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
                  / "autostart" / f"{DESKTOP_ID}.desktop")


def command() -> list:
    """启动当前这份程序的命令：打包后是可执行文件本身，源码运行时是 split-route.py。"""
    if getattr(sys, "frozen", False):
        return [os.path.realpath(sys.executable)]
    return [str(Path(__file__).resolve().parent.parent / "split-route.py")]


def _quote(arg: str) -> str:
    """按桌面项规范给 Exec 的参数加引号。"""
    if not any(c in arg for c in ' \t\n"\'\\><~|&;$*?#()`'):
        return arg
    escaped = "".join("\\" + c if c in '"`$\\' else c for c in arg)
    return f'"{escaped}"'


def exec_line(args: list) -> str:
    """桌面项 Exec 的值。"""
    return " ".join(_quote(a) for a in args).replace("%", "%%")


def desktop_entry(cmd: list) -> str:
    return "\n".join([
        "[Desktop Entry]",
        "Type=Application",
        "Name=分流路由",
        "Comment=登录后在后台启动，保持 WiFi 分流",
        f"Exec={exec_line([*cmd, HIDDEN_ARG])}",
        f"Icon={DESKTOP_ID}",
        "Terminal=false",
        "X-GNOME-Autostart-enabled=true",
        "",
    ])


def is_enabled(path: Path = AUTOSTART_PATH) -> bool:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return False
    lines = {line.strip().replace(" ", "") for line in text.splitlines()}
    return not ({"Hidden=true", "X-GNOME-Autostart-enabled=false"} & lines)


def set_enabled(on: bool, path: Path = AUTOSTART_PATH) -> None:
    if on:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(desktop_entry(command()), encoding="utf-8")
        tmp.replace(path)
    else:
        path.unlink(missing_ok=True)


def refresh(path: Path = AUTOSTART_PATH) -> bool:
    """已开启时让桌面项指向当前这份程序，程序换了位置也能开机启动。返回是否有改动。"""
    if not is_enabled(path):
        return False
    try:
        if path.read_text(encoding="utf-8") == desktop_entry(command()):
            return False
    except (OSError, UnicodeDecodeError):
        pass
    set_enabled(True, path)
    return True
