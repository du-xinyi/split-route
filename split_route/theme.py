"""配色、字体、样式表和图标。配色浅色、深色各一套，跟随系统设置。"""

import html
import re
import sys
from pathlib import Path

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import (
    QColor, QFontDatabase, QGuiApplication, QIcon, QPainter, QPalette, QPixmap,
)
from PySide6.QtSvg import QSvgRenderer

LIGHT = {
    "page": "#f6f5f4", "card": "#ffffff", "border": "#e2e2e2", "sep": "#ededed",
    "text": "#1f1f1f", "sub": "#6b6b6b", "disabled": "#b4b4b4",
    "button": "#e8e8e7", "button_hover": "#dcdcdb",
    "accent": "#3584e4", "accent_hover": "#2a76d2",
    "input": "#ffffff", "input_border": "#cfcfcf",
    "notice": "#fdf0c8", "notice_border": "#f1d98a",
    "ok": "#2e9e5b", "warn": "#d97706", "idle": "#9aa0a6",
    "track": "#c4c4c4", "scroll": "#c8c8c8", "scroll_hover": "#a8a8a8",
}
DARK = {
    "page": "#242424", "card": "#303030", "border": "#454545", "sep": "#3d3d3d",
    "text": "#f2f2f2", "sub": "#b0b0b0", "disabled": "#6e6e6e",
    "button": "#454545", "button_hover": "#525252",
    "accent": "#3584e4", "accent_hover": "#4a93ec",
    "input": "#262626", "input_border": "#505050",
    "notice": "#453a14", "notice_border": "#6b5a1e",
    "ok": "#4cc38a", "warn": "#f0a13a", "idle": "#8a8f94",
    "track": "#5c5c5c", "scroll": "#5a5a5a", "scroll_hover": "#777777",
}

# 当前生效的配色。就地更新，其他模块 import 后总能读到最新值。
colors = dict(LIGHT)

LEVELS = {True: "ok", False: "warn", None: "idle"}

# 随程序分发的字体（assets/fonts）：正文用 Noto Sans CJK SC，域名、地址等用 JetBrains Mono。
# 等宽字体没有汉字，后面跟上正文字体补齐。load_fonts() 之前（或字体文件缺失时）用系统字体。
FONT_FILES = {
    "ui": ("NotoSansSC-Regular.otf", "NotoSansSC-Bold.otf"),
    "mono": ("JetBrainsMono-Regular.ttf", "JetBrainsMono-Bold.ttf"),
}
fonts = {"mono_family": "monospace"}


def _assets() -> Path:
    # PyInstaller 打包后资源解压在 sys._MEIPASS，开发时在项目根目录
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent)) / "assets"


# 状态值里的数值、地址、网卡名、域名：含数字或点的连续字母数字符号
_VALUE_RE = re.compile(r"[A-Za-z0-9_.:/\-]*[0-9.][A-Za-z0-9_.:/\-]*")


def value_html(text: str) -> str:
    """状态值转成富文本：数值、地址、网卡名和域名用等宽字体，中文和普通单词用正文字体。"""
    out, pos = [], 0
    for m in _VALUE_RE.finditer(text):
        if not any(c.isalnum() for c in m.group()):
            continue  # 单独的“.”“…”之类不算
        out.append(html.escape(text[pos:m.start()]))
        out.append(f"<span style='font-family: {fonts['mono_family']}'>{html.escape(m.group())}</span>")
        pos = m.end()
    out.append(html.escape(text[pos:]))
    return "".join(out)


def load_fonts(app) -> None:
    """注册随程序分发的字体，并把正文字体设为程序默认字体（字号沿用系统的）。"""
    families = {}
    for role, files in FONT_FILES.items():
        for name in files:
            font_id = QFontDatabase.addApplicationFont(str(_assets() / "fonts" / name))
            if font_id >= 0 and role not in families:
                families[role] = QFontDatabase.applicationFontFamilies(font_id)[0]
    if "ui" in families:
        font = app.font()
        font.setFamilies([families["ui"]])
        app.setFont(font)
    if "mono" in families:
        fonts["mono_family"] = ", ".join(f'"{f}"' for f in (families["mono"], families.get("ui")) if f)

_STYLE = """
QStatusBar { background: %(page)s; color: %(sub)s; }
QStatusBar::item { border: none; }
#page { background: %(page)s; }

#card, #hero { background: %(card)s; border: 1px solid %(border)s; border-radius: 10px; }
#hero[level="warn"] { background: %(notice)s; border-color: %(notice_border)s; }
#heroTitle { font-size: 17px; font-weight: 600; }
#heroMark { font-size: 22px; }
#mark { font-size: 15px; }
#mark[level="ok"], #heroMark[level="ok"] { color: %(ok)s; }
#mark[level="warn"], #heroMark[level="warn"] { color: %(warn)s; }
#mark[level="idle"], #heroMark[level="idle"] { color: %(idle)s; }
#sep { background: %(sep)s; border: none; }
#sectionTitle { font-weight: 600; font-size: 14px; }
#rowSub, #rowKey { color: %(sub)s; }
#rowTitle { font-size: 14px; }
#rowSub:disabled, #rowTitle:disabled { color: %(disabled)s; }
#formError { color: %(warn)s; }

QPushButton { padding: 5px 14px; border-radius: 6px; background: %(button)s; border: none; }
QPushButton:hover { background: %(button_hover)s; }
QPushButton:disabled { color: %(disabled)s; }
QPushButton#primary { background: %(accent)s; color: white; }
QPushButton#primary:hover { background: %(accent_hover)s; }
QPushButton#primary:disabled { background: %(button)s; color: %(disabled)s; }

QLineEdit, QComboBox, QPlainTextEdit {
    background: %(input)s; border: 1px solid %(input_border)s; border-radius: 6px; padding: 4px 8px;
}
QLineEdit:focus, QComboBox:focus, QPlainTextEdit:focus { border-color: %(accent)s; }
QLineEdit:disabled, QComboBox:disabled, QPlainTextEdit:disabled { color: %(disabled)s; }
QComboBox QLineEdit { background: transparent; border: none; padding: 0; }
QComboBox::drop-down { border: none; width: 26px; }
QPlainTextEdit#domains { background: transparent; border: none; padding: 0; font-family: %(mono_family)s; }

QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: %(scroll)s; border-radius: 3px; min-height: 30px; }
QScrollBar::handle:vertical:hover { background: %(scroll_hover)s; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; width: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: none; }
"""


def _palette() -> QPalette:
    c = {k: QColor(v) for k, v in colors.items()}
    p = QPalette()
    for role, key in (
        (QPalette.Window, "page"), (QPalette.WindowText, "text"),
        (QPalette.Base, "card"), (QPalette.AlternateBase, "page"), (QPalette.Text, "text"),
        (QPalette.Button, "button"), (QPalette.ButtonText, "text"),
        (QPalette.ToolTipBase, "card"), (QPalette.ToolTipText, "text"),
        (QPalette.PlaceholderText, "idle"), (QPalette.Highlight, "accent"), (QPalette.Link, "accent"),
    ):
        p.setColor(role, c[key])
    p.setColor(QPalette.HighlightedText, QColor("white"))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        p.setColor(QPalette.Disabled, role, c["disabled"])
    return p


def apply(app, dark: bool) -> None:
    colors.update(DARK if dark else LIGHT)
    app.setPalette(_palette())
    app.setStyleSheet(_STYLE % {**colors, **fonts})
    for w in app.allWidgets():  # 自绘控件（开关）直接读 colors，需要重画
        w.update()


def follow_system(app) -> None:
    """按系统的浅色/深色设置应用配色，并在系统切换时跟着切换。"""
    hints = QGuiApplication.styleHints()
    hints.colorSchemeChanged.connect(lambda scheme: apply(app, scheme == Qt.ColorScheme.Dark))
    apply(app, hints.colorScheme() == Qt.ColorScheme.Dark)


def set_level(widget, level) -> None:
    """设置控件的 level 属性（ok / warn / idle），样式表据此着色。"""
    name = LEVELS[level]
    if widget.property("level") != name:
        widget.setProperty("level", name)
        widget.style().unpolish(widget)
        widget.style().polish(widget)


# 图标 assets/icon.svg 里的三个颜色（背景上、背景下、淡色的那一路），按状态整体替换。
ICON_COLORS = {
    True: ("#4c9cf6", "#1f62cf", "#a9cdfa"),   # 已生效：蓝
    False: ("#f6a53c", "#d8700c", "#fbd7a3"),  # 需要处理：橙
    None: ("#9ba2a9", "#646b72", "#d0d4d8"),   # 未启用：灰
}
_icons = {}


def app_icon(level=True) -> QIcon:
    """窗口、托盘和应用菜单共用的图标。底色表示状态，与界面深浅无关。"""
    if level not in _icons:
        try:
            svg = (_assets() / "icon.svg").read_text(encoding="utf-8")
        except OSError:
            return QIcon.fromTheme("network-wireless")
        for normal, tinted in zip(ICON_COLORS[True], ICON_COLORS[level]):
            svg = svg.replace(normal, tinted)
        renderer = QSvgRenderer(QByteArray(svg.encode()))
        icon = QIcon()
        for size in (16, 22, 24, 32, 48, 64, 128, 256):
            pm = QPixmap(size, size)
            pm.fill(Qt.transparent)
            p = QPainter(pm)
            renderer.render(p)
            p.end()
            icon.addPixmap(pm)
        _icons[level] = icon
    return _icons[level]
