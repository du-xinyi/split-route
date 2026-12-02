"""供用户确认分流网络的本机配置。"""

from dataclasses import replace
from ipaddress import IPv4Address, IPv4Network

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFormLayout, QFrame, QLabel, QLineEdit, QPlainTextEdit,
    QVBoxLayout,
)

from . import net, theme
from .config import Config


class Combo(QComboBox):
    """可编辑的下拉框。样式表接管边框后 Qt 不再画下拉箭头，这里自己画。"""

    def __init__(self):
        super().__init__()
        self.setEditable(True)

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        color = QColor(theme.colors["sub" if self.isEnabled() else "disabled"])
        p.setPen(QPen(color, 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        x, y = self.width() - 15, self.height() / 2
        p.drawPolyline([QPointF(x - 4, y - 2), QPointF(x, y + 2), QPointF(x + 4, y - 2)])


class NetworkSettings(QDialog):
    def __init__(self, cfg: Config, parent=None, *, active: bool = False):
        super().__init__(parent)
        self.setWindowTitle("网络设置")
        self.setMinimumWidth(480)
        self.cfg = cfg
        self.wifi = Combo()
        self.wired = Combo()
        devices = net.run("nmcli", "-t", "-e", "no", "-f", "TYPE,DEVICE", "device", "status")
        for line in devices.splitlines():
            kind, _, device = line.partition(":")
            if kind == "wifi":
                self.wifi.addItem(device)
            elif kind == "ethernet":
                self.wired.addItem(device)
        if cfg.wifi_device:
            self.wifi.setCurrentText(cfg.wifi_device)
        if cfg.wired_device:
            self.wired.setCurrentText(cfg.wired_device)
        self.connections = QPlainTextEdit()
        self.connections.setPlaceholderText("每行一个 NetworkManager 连接名称")
        self.connections.setFixedHeight(76)
        self.gateway = QLineEdit(cfg.gateway)
        self.cidr = QLineEdit(cfg.fakeip_cidr)
        if cfg.wifi_connections or cfg.gateway:
            self.connections.setPlainText("\n".join(cfg.wifi_connections))
        elif self.wifi.currentText():
            self.suggest_network()
        self.wifi.textActivated.connect(self.suggest_network)

        card = QFrame(objectName="card")
        form = QFormLayout(card)
        form.setContentsMargins(16, 14, 16, 14)
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(10)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        form.addRow("分流 WiFi 网卡", self.wifi)
        form.addRow("有线网卡", self.wired)
        form.addRow("分流 WiFi 连接", self.connections)
        form.addRow("分流网关（IPv4）", self.gateway)
        form.addRow("代理的假 IP 网段", self.cidr)

        self.error = QLabel(objectName="formError", wordWrap=True)
        self.error.hide()
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        save = buttons.button(QDialogButtonBox.Save)
        save.setText("保存")
        save.setObjectName("primary")
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        if active:
            for widget in (self.wifi, self.wired, self.connections, self.gateway, self.cidr):
                widget.setEnabled(False)
            self.show_error("当前分流已生效，关闭「启用域名分流」后即可修改网络设置。")
            save.setEnabled(False)
            buttons.button(QDialogButtonBox.Cancel).setText("关闭")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 18, 20, 16)
        outer.setSpacing(12)
        outer.addWidget(card)
        outer.addWidget(self.error)
        outer.addWidget(buttons)

    def show_error(self, text: str) -> None:
        self.error.setText(text)
        self.error.show()

    def suggest_network(self) -> None:
        wifi = net.device_info(self.wifi.currentText())
        self.connections.setPlainText(wifi.connection if wifi.connected else "")
        self.gateway.setText(wifi.gateway)

    def accept(self) -> None:
        wifi = self.wifi.currentText().strip()
        wired = self.wired.currentText().strip()
        names = [s.strip() for s in self.connections.toPlainText().splitlines() if s.strip()]
        if not wifi or not wired or wifi == wired or not names:
            self.show_error("请选择两块不同的网卡，并填写分流 WiFi 的连接名称。")
            return
        try:
            gateway = IPv4Address(self.gateway.text().strip())
            cidr = IPv4Network(self.cidr.text().strip())
        except ValueError:
            self.show_error("请填写有效的 IPv4 网关和网络前缀（例如 198.18.0.0/15）。")
            return
        self.cfg = replace(self.cfg, wifi_device=wifi, wired_device=wired,
                           wifi_connections=names, gateway=str(gateway), fakeip_cidr=str(cidr))
        super().accept()
