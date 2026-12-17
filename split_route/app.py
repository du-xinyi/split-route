"""PySide6（Qt）界面。"""

import ctypes
import os
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time

from PySide6.QtCore import QObject, QRectF, QSize, QSocketNotifier, Qt, QTimer, Signal, Slot
from PySide6.QtDBus import QDBusConnection, QDBusInterface
from PySide6.QtGui import QAction, QColor, QKeySequence, QPainter, QShortcut
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import (
    QAbstractButton, QApplication, QFrame, QHBoxLayout, QLabel, QMainWindow, QMenu, QPlainTextEdit,
    QPushButton, QScrollArea, QSystemTrayIcon, QVBoxLayout, QWidget,
)

from . import config as cfgmod
from . import autostart, desktop, net, theme
from .network_settings import NetworkSettings
from .summary import REAPPLY, SETTINGS, summarize

APP_ID = autostart.DESKTOP_ID
TITLE = "分流路由"
REFRESH_MS = 5000
AUTO_COOLDOWN = 20  # 两次自动恢复之间的最小间隔（秒）
TRAY_WAIT = 30  # 开机自启时最多等托盘就绪多久（秒）

MARKS = {True: "✔", False: "⚠", None: "•"}
ACTION_LABELS = {SETTINGS: "网络设置", REAPPLY: "重新应用"}


class Bridge(QObject):
    """把后台线程的结果送回主线程（跨线程信号是排队投递的）。"""
    done = Signal(object, object, object)

    def __init__(self):
        super().__init__()
        self.done.connect(self._dispatch)

    @Slot(object, object, object)
    def _dispatch(self, callback, res, err):
        callback(res, err)


_bridge = None


def in_background(work, done):
    """在线程里执行 work()，结束后在主线程调用 done(result, error)。"""
    def runner():
        try:
            res, err = work(), None
        except Exception as e:  # noqa: BLE001 —— 错误展示给用户
            res, err = None, e
        _bridge.done.emit(done, res, err)
    threading.Thread(target=runner, daemon=True).start()


class Switch(QAbstractButton):
    """开关控件。只用 clicked 信号响应用户操作，程序里 setChecked 不会触发动作。"""

    def __init__(self, checked=False):
        super().__init__()
        self.setCheckable(True)
        self.setChecked(checked)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(self.sizeHint())

    def sizeHint(self):
        return QSize(44, 24)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        track = QColor(theme.colors["accent" if self.isChecked() else "track"])
        knob = QColor("white")
        if not self.isEnabled():
            track.setAlpha(90)
            knob.setAlpha(220)
        p.setBrush(track)
        p.drawRoundedRect(QRectF(0, 0, 44, 24), 12, 12)
        p.setBrush(knob)
        p.drawEllipse(QRectF(22 if self.isChecked() else 2, 2, 20, 20))


class Row(QWidget):
    """卡片里的一行。compact 时标题和内容排在同一行，用于状态明细。"""

    def __init__(self, title, subtitle="", trailing=None, mark=True, compact=False, key_width=80):
        super().__init__()
        pad = 7 if compact else 10
        h = QHBoxLayout(self)
        h.setContentsMargins(14, pad, 14, pad)
        h.setSpacing(12)
        self.mark = None
        if mark:
            self.mark = QLabel(objectName="mark", alignment=Qt.AlignCenter)
            self.mark.setFixedWidth(18)
            h.addWidget(self.mark)
        self.title = QLabel(title, objectName="rowKey" if compact else "rowTitle")
        self.compact = compact
        self.sub = QLabel(subtitle, objectName="rowValue" if compact else "rowSub",
                          wordWrap=True, textFormat=Qt.RichText if compact else Qt.PlainText)
        self.sub.setTextInteractionFlags(Qt.TextSelectableByMouse)
        if compact:
            self.title.setFixedWidth(key_width)
            h.addWidget(self.title)
            h.addWidget(self.sub, 1)
        else:
            v = QVBoxLayout()
            v.setSpacing(2)
            v.addWidget(self.title)
            v.addWidget(self.sub)
            h.addLayout(v, 1)
        if trailing is not None:
            h.addWidget(trailing)
        if mark:
            self.set(None, subtitle or "…")
        else:
            self.sub.setVisible(bool(subtitle))

    def set(self, ok, text):
        self.mark.setText(MARKS[ok])
        theme.set_level(self.mark, ok)
        self.sub.setText(theme.value_html(text) if self.compact else text)


class Hero(QFrame):
    """窗口顶部的总结：当前状态、一句说明，需要处理时带一个按钮。"""

    def __init__(self):
        super().__init__(objectName="hero")
        h = QHBoxLayout(self)
        h.setContentsMargins(16, 14, 14, 14)
        h.setSpacing(12)
        self.mark = QLabel(objectName="heroMark", alignment=Qt.AlignCenter)
        self.mark.setFixedWidth(28)
        self.title = QLabel(objectName="heroTitle", textFormat=Qt.PlainText)
        self.text = QLabel(objectName="rowSub", wordWrap=True, textFormat=Qt.PlainText)
        self.button = QPushButton()
        v = QVBoxLayout()
        v.setSpacing(3)
        v.addWidget(self.title)
        v.addWidget(self.text)
        h.addWidget(self.mark)
        h.addLayout(v, 1)
        h.addWidget(self.button)

    def show_summary(self, s):
        self.mark.setText(MARKS[s.level])
        theme.set_level(self.mark, s.level)
        theme.set_level(self, s.level)
        self.title.setText(s.title)
        self.text.setText(s.text)
        self.text.setVisible(bool(s.text))
        self.button.setText(ACTION_LABELS.get(s.action, ""))
        self.button.setVisible(bool(s.action))


class GrowingText(QPlainTextEdit):
    """高度随行数变化的文本框，最高 MAX_LINES 行。没超出时滚轮交给外层页面，超出后在框内滚动。"""
    MIN_LINES = 6
    MAX_LINES = 12

    def __init__(self, text=""):
        super().__init__(text)
        self.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.blockCountChanged.connect(self._fit)

    def _overflow(self) -> bool:
        return self.blockCount() > self.MAX_LINES

    def _fit(self, *_):
        lines = min(max(self.blockCount(), self.MIN_LINES), self.MAX_LINES)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded if self._overflow() else Qt.ScrollBarAlwaysOff)
        chrome = 2 * (self.frameWidth() + self.document().documentMargin())
        self.setFixedHeight(int(lines * self.fontMetrics().lineSpacing() + chrome) + 6)

    def showEvent(self, event):
        super().showEvent(event)
        self._fit()  # 字体在套用样式后才确定

    def wheelEvent(self, event):
        if self._overflow():
            super().wheelEvent(event)
        else:
            event.ignore()  # 让外层页面滚动


def _sni_host_ready() -> bool:
    """DBus 托盘（StatusNotifier）的宿主是否已经就绪，例如 GNOME 的 AppIndicator 扩展。"""
    bus = QDBusConnection.sessionBus()
    if not bus.isConnected():
        return False
    props = QDBusInterface("org.kde.StatusNotifierWatcher", "/StatusNotifierWatcher",
                           "org.freedesktop.DBus.Properties", bus)
    if not props.isValid():
        return False
    args = props.call("Get", "org.kde.StatusNotifierWatcher", "IsStatusNotifierHostRegistered").arguments()
    value = args[0] if args else False
    return bool(value.variant() if hasattr(value, "variant") else value)


class Window(QMainWindow):
    def __init__(self, hidden=False):
        """hidden：开机自启，收在托盘里，不显示窗口。"""
        super().__init__()
        self.setWindowTitle(TITLE)
        self.setWindowIcon(theme.app_icon(True))
        self.resize(600, 820)
        self.cfg, self._cfg_problem = cfgmod.load_or_reset()
        self.st = None
        self._summary = None
        self._busy = False
        self._refreshing = False
        self._editing_network = False
        self._quitting = False
        self._last_auto = 0.0

        refresh_action = QAction("刷新", self)  # 状态每 5 秒自动刷新，F5 立即刷新
        refresh_action.setShortcut(QKeySequence.Refresh)
        refresh_action.triggered.connect(self.refresh)
        self.addAction(refresh_action)
        quit_action = QAction("退出", self)
        quit_action.setShortcut(QKeySequence.Quit)
        quit_action.triggered.connect(self.quit)
        self.addAction(quit_action)
        self.busy_label = QLabel("处理中…")
        self.busy_label.hide()
        self.statusBar().addPermanentWidget(self.busy_label)

        self.page = QWidget(objectName="page")
        self.lay = QVBoxLayout(self.page)
        self.lay.setContentsMargins(20, 18, 20, 20)
        self.lay.setSpacing(18)
        self.hero = Hero()
        self.hero.button.clicked.connect(self.on_hero_action)
        self.lay.addWidget(self.hero)
        self._build_controls()
        self._build_status()
        self._build_diag()
        self._build_domains()
        self.lay.addStretch(1)

        self.scroll = QScrollArea(widgetResizable=True, frameShape=QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setWidget(self.page)
        self.setCentralWidget(self.scroll)

        self.tray = None
        self._tray_shown = None  # 托盘上已显示的 (level, title)
        self._tray_hinted = False
        if hidden:
            self._wait_for_tray()
        else:
            self._build_tray()
        self._update_sensitivity()
        self._update_summary()
        self.refresh()
        self.timer = QTimer(self, interval=REFRESH_MS)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()

    def createPopupMenu(self):
        return None  # 不需要“隐藏工具栏”的右键菜单

    # ---------- 构建界面 ----------

    def _section(self, title=None, button=None):
        """一张卡片，可带标题和标题右侧的按钮。返回 (整个区块, 卡片内的布局)。"""
        section = QWidget()
        box = QVBoxLayout(section)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(8)
        if title or button is not None:
            head = QHBoxLayout()
            head.addWidget(QLabel(title or "", objectName="sectionTitle"), 1)
            if button is not None:
                head.addWidget(button)
            box.addLayout(head)
        card = QFrame(objectName="card")
        body = QVBoxLayout(card)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        box.addWidget(card)
        self.lay.addWidget(section)
        return section, body

    @staticmethod
    def _add(body, row):
        if body.count():
            sep = QFrame(objectName="sep")
            sep.setFixedHeight(1)
            body.addWidget(sep)
        body.addWidget(row)
        return row

    def _build_controls(self):
        _, body = self._section()
        self.sw_enable = Switch(self.cfg.enabled)
        self.sw_enable.clicked.connect(self.on_enable_clicked)
        self.row_enable = self._add(body, Row("启用域名分流", trailing=self.sw_enable, mark=False))
        self.sw_dns = Switch(self.cfg.dns_exclusive)
        self.sw_dns.clicked.connect(self.on_dns_clicked)
        self.row_dns = self._add(body, Row("列表外域名走有线 DNS", trailing=self.sw_dns, mark=False))
        self.row_dns.setToolTip("关闭时列表外域名也可能被 WiFi 解析成假 IP、绕到代理；拔掉网线时由 WiFi 接管")
        self.sw_boot = Switch(autostart.is_enabled())
        self.sw_boot.clicked.connect(self.on_boot_clicked)
        self._add(body, Row("开机自动启动", trailing=self.sw_boot, mark=False))

    def _build_status(self):
        self.settings_btn = QPushButton("设置")
        self.settings_btn.clicked.connect(self.edit_network)
        self.net_section, body = self._section("网络", self.settings_btn)
        # 网络和诊断两张卡片的值对齐：左列宽度按最长的标签（通常是诊断用的域名）
        keys = ("WiFi", "有线", "默认出口", "假 IP 路由", "分流域名", "列表外 DNS")
        self.key_width = max(self.fontMetrics().horizontalAdvance(k) + 12 for k in
                             (*keys, self.cfg.test_host_listed, self.cfg.test_host_other))
        self.r_wifi, self.r_wired, self.r_default, self.r_route, self.r_domains, self.r_dns = (
            self._add(body, Row(k, compact=True, key_width=self.key_width)) for k in keys)

    def _build_diag(self):
        self.test_btn = QPushButton("测试")
        self.test_btn.clicked.connect(self.on_test)
        self.diag_section, body = self._section("诊断", self.test_btn)
        self.r_t_listed, self.r_t_other = (
            self._add(body, Row(h, "—", compact=True, key_width=self.key_width))
            for h in (self.cfg.test_host_listed, self.cfg.test_host_other))

    def _build_domains(self):
        btn = QPushButton("保存", objectName="primary", toolTip="Ctrl+S")
        btn.clicked.connect(self.on_save_domains)
        _, body = self._section("分流域名", btn)
        self.text = GrowingText("\n".join(self.cfg.domains))
        self.text.setObjectName("domains")
        self.text.setPlaceholderText("每行一个域名，自动包含子域名")
        self.text.cursorPositionChanged.connect(self._follow_cursor)
        save = QShortcut(QKeySequence.Save, self.text)
        save.setContext(Qt.WidgetShortcut)
        save.activated.connect(self.on_save_domains)
        body.setContentsMargins(10, 8, 10, 8)
        body.addWidget(self.text)

    def _build_tray(self):
        """有系统托盘时，关闭窗口只是收进托盘，程序继续运行并保持分流。"""
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self._tray_menu = menu = QMenu()
        self.tray_status = menu.addAction("")
        self.tray_status.setEnabled(False)
        menu.addSeparator()
        menu.addAction("显示窗口").triggered.connect(self.show_window)
        menu.addAction("退出").triggered.connect(self.quit)
        self.tray = QSystemTrayIcon(theme.app_icon(None), self)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()
        QApplication.setQuitOnLastWindowClosed(False)

    def _wait_for_tray(self):
        """开机自启时托盘可能比程序晚就绪。Qt 只检测一次 DBus 托盘并缓存结果，
        所以先等托盘宿主出现再建托盘；等不到就显示窗口，免得程序在后台运行却没有任何入口。"""
        deadline = time.monotonic() + TRAY_WAIT

        def poll():
            if not (_sni_host_ready() or time.monotonic() >= deadline):
                return
            timer.stop()
            self._build_tray()
            if self.tray is None:
                self.show_window()
            else:
                self._update_summary()

        timer = QTimer(self, interval=1000)
        timer.timeout.connect(poll)
        timer.start()
        poll()

    # ---------- 窗口与托盘 ----------

    def show_window(self, *_):
        self.setWindowState(self.windowState() & ~Qt.WindowMinimized)
        self.show()
        self.raise_()
        self.activateWindow()

    def _on_tray_activated(self, reason):
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.show_window()

    def prepare_quit(self, *_):
        """系统注销或关机时不要拦着窗口关闭。"""
        self._quitting = True

    def quit(self, *_):
        self._quitting = True
        if self.tray is not None:
            self.tray.hide()
        QApplication.quit()

    def restore_network(self):
        """退出时撤销分流对网络的修改。不改“启用域名分流”的选择，下次启动会重新应用。

        接在 aboutToQuit 上，托盘退出、Ctrl+Q、终端信号和注销关机都会经过这里。"""
        cfg, st = self.cfg, self.st
        if not cfg.configured or not (cfg.enabled or (st and (st.applied or st.wired_catchall))):
            return
        try:
            net.disable(cfg)
        except Exception as e:  # noqa: BLE001 —— 已在退出，只能输出到终端
            print(f"退出时恢复网络失败：{e}", file=sys.stderr)

    def closeEvent(self, event):
        if self._quitting or self.tray is None or not self.tray.isVisible():
            event.accept()
            return
        event.ignore()
        self.hide()
        if not self._tray_hinted:
            self._tray_hinted = True
            self.tray.showMessage(TITLE, "仍在后台运行并保持分流。从托盘退出时会恢复网络",
                                  QSystemTrayIcon.Information, 6000)

    def _follow_cursor(self):
        if self.text.hasFocus():
            QTimer.singleShot(0, self._scroll_to_cursor)  # 等文本框的高度更新完

    def _scroll_to_cursor(self):
        p = self.text.viewport().mapTo(self.page, self.text.cursorRect().center())
        self.scroll.ensureVisible(p.x(), p.y(), 0, 40)

    # ---------- 状态刷新 ----------

    @Slot()
    def refresh(self):
        self.sw_boot.setChecked(autostart.is_enabled())  # 可能在桌面的“启动应用程序”里被改过
        if not self.cfg.configured:
            self._update_sensitivity()
            self._update_summary()
        elif not self._refreshing and not self._editing_network:
            self._refreshing = True
            cfg = self.cfg
            def done(st, err):
                self._refreshing = False
                if cfg is self.cfg:
                    self._on_status(st, err)
                else:
                    self.refresh()
            in_background(lambda: net.collect_status(cfg), done)

    def _on_status(self, st, err):
        if err:
            self.toast(f"读取状态失败：{err}")
            return
        self.st = st
        cfg = self.cfg

        w = st.wifi
        if not w.connected:
            self.r_wifi.set(False, f"{w.name} {net.state_text(w)}")
        else:
            self.r_wifi.set(st.on_split_wifi, f"{w.connection} · {w.ipv4} via {w.gateway}"
                            + ("" if st.on_split_wifi else "（未选为分流连接）"))
        d = st.wired
        self.r_wired.set(True if d.connected else None,
                         f"{d.connection} · {d.ipv4} via {d.gateway}" if d.connected else f"{d.name} {net.state_text(d, wired=True)}")
        self.r_default.set(True if st.default_dev else False,
                           f"{st.default_dev} via {st.default_gw or '直连'}" if st.default_dev else "无默认路由")
        # 未启用时“缺失”是正常的，用中性标记；启用了却缺失才警告
        bad = False if cfg.enabled else None
        self.r_route.set(True if st.route_ok else bad, f"{cfg.fakeip_cidr} {st.route_desc}")
        n, total = len(cfg.domains) - len(st.missing_domains), len(cfg.domains)
        if not st.missing_domains or not cfg.enabled:
            self.r_domains.set(True if not st.missing_domains else None, f"{n}/{total}")
        else:
            more = "…" if len(st.missing_domains) > 4 else ""
            self.r_domains.set(bad, f"{n}/{total} · 缺 {', '.join(st.missing_domains[:4])}{more}")
        dr = st.dns_default_route
        if dr is None:
            self.r_dns.set(None, "未知")
        elif dr and not st.wired.connected:
            self.r_dns.set(True, "WiFi（有线未连接）")
        elif dr:
            self.r_dns.set(None, "有线和 WiFi，可能得到假 IP" if cfg.enabled else "有线和 WiFi")
        elif st.wired.connected:
            self.r_dns.set(True, "有线")
        else:
            self.r_dns.set(False, "无法解析（有线未连接）")

        # 开关表示用户的选择；暂时失效（WiFi 重连、拔掉网线）由顶部概要和网络卡片显示
        self.sw_enable.setChecked(cfg.enabled or st.applied)
        self.sw_dns.setChecked(cfg.dns_exclusive or st.wired_catchall)
        self._update_sensitivity()
        self._update_summary()
        self._maintain()

    def _update_sensitivity(self):
        st, idle = self.st, not self._busy
        for section in (self.net_section, self.diag_section):
            section.setVisible(self.cfg.configured)  # 未配置时没有内容可看，由顶部按钮引导去设置
        self.settings_btn.setEnabled(idle and (st is not None or not self.cfg.configured))
        self.hero.button.setEnabled(idle)
        self.test_btn.setEnabled(st is not None)
        self.row_enable.setEnabled(idle and st is not None and (st.on_split_wifi or st.applied))
        self.row_dns.setEnabled(idle and st is not None and st.wired.connected)

    def _update_summary(self):
        s = self._summary = summarize(self.cfg, self.st, self._cfg_problem)
        self.hero.show_summary(s)
        if self.tray is not None and self._tray_shown != (s.level, s.title):
            self._tray_shown = (s.level, s.title)
            self.tray.setIcon(theme.app_icon(s.level))
            self.tray.setToolTip(f"{TITLE} · {s.title}")
            self.tray_status.setText(s.title)

    def _maintain(self):
        """分流启用期间自动维持：WiFi 重连后重新应用，插回网线后重新接管列表外域名的 DNS。"""
        if (self._busy or self._editing_network
                or time.monotonic() - self._last_auto < AUTO_COOLDOWN):
            return
        plan = net.maintain_plan(self.cfg, self.st)
        if not plan:
            return
        self._last_auto = time.monotonic()
        labels = "、".join(label for label, _ in plan)
        self.run_action(f"自动恢复：{labels}", lambda: [fn() for _, fn in plan])

    # ---------- 动作 ----------

    def edit_network(self, *_):
        self._editing_network = True
        try:
            dialog = NetworkSettings(self.cfg, self, active=bool(self.st and self.st.applied))
            if not dialog.exec() or dialog.cfg == self.cfg:
                return
            dialog.cfg.enabled = False
            cfgmod.save(dialog.cfg)
            self.cfg = dialog.cfg
            self.st = None
            self._update_sensitivity()
            self._update_summary()
        except (OSError, net.CommandError) as err:
            self.toast(f"网络设置失败：{err}")
        finally:
            self._editing_network = False
            self.refresh()

    def run_action(self, label, fn):
        if self._busy:
            return
        self._busy = True
        self.busy_label.show()
        self._update_sensitivity()

        def done(_res, err):
            self._busy = False
            self.busy_label.hide()
            self.toast(f"{label}失败：{err}" if err else f"{label}完成")
            if err and self.tray is not None and not self.isVisible():
                self.tray.showMessage(TITLE, f"{label}失败：{err}", QSystemTrayIcon.Warning, 8000)
            self.refresh()

        in_background(fn, done)

    def toast(self, text):
        self.statusBar().showMessage(text, 6000)

    def save_cfg(self):
        try:
            cfgmod.save(self.cfg)
        except OSError as e:
            self.toast(f"保存配置失败：{e}")

    def on_enable_clicked(self, on):
        self.cfg.enabled = on
        self.save_cfg()
        cfg = self.cfg
        if on:
            self.run_action("启用分流", lambda: net.enable(cfg))
        else:
            self.run_action("关闭分流", lambda: net.disable(cfg))

    def on_dns_clicked(self, exclusive):
        self.cfg.dns_exclusive = exclusive
        self.save_cfg()
        cfg = self.cfg
        self.run_action("切换列表外域名的 DNS", lambda: net.set_wired_catchall(cfg, exclusive))

    def on_boot_clicked(self, on):
        try:
            autostart.set_enabled(on)
        except OSError as e:
            self.toast(f"设置开机自动启动失败：{e}")
        self.sw_boot.setChecked(autostart.is_enabled())

    def on_hero_action(self):
        action, cfg = self._summary.action, self.cfg
        if action == SETTINGS:
            self.edit_network()
        elif action == REAPPLY:
            self.run_action("重新应用分流", lambda: net.enable(cfg))

    def on_save_domains(self):
        good, bad = net.normalize_domains(self.text.toPlainText())
        if bad:
            self.toast(f"无效域名：{' '.join(bad[:5])}")
            return
        if not good:
            self.toast("域名列表不能为空")
            return
        self.cfg.domains = good
        self.save_cfg()
        cleaned = "\n".join(good)
        if cleaned != self.text.toPlainText():  # 没变化时不重设，免得光标跳回开头
            self.text.setPlainText(cleaned)
        cfg, st = self.cfg, self.st
        if st and (st.applied or (cfg.enabled and st.on_split_wifi)):
            self.run_action("更新分流域名", lambda: net.apply_routing(cfg))
        else:
            self.toast("已保存，启用分流时生效")
            self.refresh()

    def on_test(self):
        cfg = self.cfg
        for r in (self.r_t_listed, self.r_t_other):
            r.set(None, "测试中…")

        def probe(host):
            try:
                ips, link = net.resolve(host)
            except net.CommandError as e:
                return None, str(e)
            if not ips:
                return None, "没有 IPv4 结果"
            route = net.route_get(ips[0])
            return (ips[0], link, route.get("dev", "?"), route.get("gateway", "直连")), None

        def done(res, err):
            if err:
                self.toast(f"测试失败：{err}")
                return
            st = self.st
            for row, (r, e), listed in ((self.r_t_listed, res[0], True), (self.r_t_other, res[1], False)):
                if e:
                    row.set(False, e)
                    continue
                ip, link, dev, gw = r
                fake = net.in_cidr(ip, cfg.fakeip_cidr)
                text = f"{ip}{'（假 IP）→ ' if fake else ' → '}{dev} via {gw}"
                if link and link != dev:  # 解析和出口不在同一块网卡时才值得指出
                    text += f" · 由 {link} 解析"
                if listed:
                    ok = fake and dev == cfg.wifi_device
                elif st and st.wired.connected:
                    ok = dev == cfg.wired_device
                else:
                    ok = None  # 没有有线时没有“应该”的出口
                row.set(ok, text)

        in_background(lambda: (probe(cfg.test_host_listed), probe(cfg.test_host_other)), done)


def _instance_socket() -> str:
    base = os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir()
    return os.path.join(base, f"split-route-{os.getuid()}.sock")


XCB_CURSOR_LIB = "libxcb-cursor.so.0"  # 不直接写进 CDLL()，免得 PyInstaller 按字面量去收集它
XCB_CURSOR_HINT = "缺少 libxcb-cursor0，无法打开窗口。请先安装：sudo apt install libxcb-cursor0"


def _choose_platform() -> bool:
    """Qt 6.5 起 xcb 平台插件依赖 libxcb-cursor，缺少时 Qt 会直接中止（核心转储）。
    提前检查：Wayland 会话改用 wayland 插件；纯 X11 会话给出可读的说明，返回 False。"""
    if os.environ.get("QT_QPA_PLATFORM") or not os.environ.get("DISPLAY"):
        return True
    try:
        ctypes.CDLL(XCB_CURSOR_LIB)  # 打包后的程序自带这个库
        return True
    except OSError:
        pass
    if os.environ.get("WAYLAND_DISPLAY"):
        os.environ["QT_QPA_PLATFORM"] = "wayland"
        return True
    print(f"错误：{XCB_CURSOR_HINT}", file=sys.stderr)
    try:  # 从应用菜单启动时看不到终端输出，用桌面通知告诉用户
        subprocess.run(["notify-send", "-i", "dialog-error", TITLE, XCB_CURSOR_HINT], timeout=5)
    except (OSError, subprocess.SubprocessError):
        pass
    return False


def _quit_on_signals(win) -> None:
    """终端里按 Ctrl+C、关掉终端或被 kill 时，走正常的退出流程（收起托盘、删掉单实例套接字）。

    Qt 的事件循环在 C++ 里运行，Python 的信号处理函数要等到有 Python 代码执行时才会被调用，
    所以用 wakeup fd 在收到信号时唤醒事件循环。"""
    rsock, wsock = socket.socketpair()
    rsock.setblocking(False)
    wsock.setblocking(False)
    signal.set_wakeup_fd(wsock.fileno())
    notifier = QSocketNotifier(rsock.fileno(), QSocketNotifier.Read, win)

    def drain():
        try:
            rsock.recv(64)
        except OSError:
            pass

    notifier.activated.connect(drain)
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, lambda *_: win.quit())
    win._signal_wakeup = (rsock, wsock, notifier)  # 保持引用


def _install_cli() -> int:
    """split-route --install：把当前这份程序登记到应用菜单，然后退出。"""
    try:
        desktop.install()
    except OSError as e:
        print(f"错误：登记应用菜单失败：{e}", file=sys.stderr)
        return 1
    print(f"应用菜单：{desktop.DESKTOP_PATH}")
    print(f"图标：{desktop.ICON_PATH}")
    print(f"程序：{autostart.command()[0]}")
    return 0


def _register() -> None:
    """打包后的程序每次启动都登记一次菜单条目和图标（见 desktop.py），
    开机自动启动项也跟着指向这份程序。失败不影响使用。"""
    if not getattr(sys, "frozen", False):
        return
    try:
        changed = desktop.install()
        changed = autostart.refresh() or changed
    except OSError:
        return
    if changed:
        time.sleep(1.0)  # 让桌面先认出新条目，再开窗口，Dock 上才是这个图标


def main():
    global _bridge
    if "--install" in sys.argv[1:]:
        return _install_cli()
    if not _choose_platform():
        return 1
    QApplication.setApplicationName("split-route")
    QApplication.setDesktopFileName(APP_ID)
    app = QApplication(sys.argv)

    # 已经有一个实例在运行（可能收在托盘里）：让它显示窗口，自己退出。
    path = _instance_socket()
    probe = QLocalSocket()
    probe.connectToServer(path)
    if probe.waitForConnected(500):
        probe.disconnectFromServer()
        return 0
    QLocalServer.removeServer(path)  # 清掉上次异常退出留下的套接字
    server = QLocalServer(app)
    server.listen(path)
    _register()

    app.setStyle("Fusion")
    app.setWindowIcon(theme.app_icon(True))
    theme.load_fonts(app)
    theme.follow_system(app)
    _bridge = Bridge()
    hidden = autostart.HIDDEN_ARG in sys.argv[1:]
    win = Window(hidden)

    def on_second_instance():
        server.nextPendingConnection().deleteLater()
        win.show_window()

    server.newConnection.connect(on_second_instance)
    app.commitDataRequest.connect(win.prepare_quit)
    app.aboutToQuit.connect(win.restore_network)
    _quit_on_signals(win)
    if not hidden:
        win.show()
    code = app.exec()
    server.close()  # 删掉单实例套接字
    return code
