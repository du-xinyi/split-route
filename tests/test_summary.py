import unittest

from split_route import net
from split_route.config import Config
from split_route.summary import REAPPLY, RESTORE_DNS, SETTINGS, summarize
from tests.test_net import status

CFG = dict(wifi_device="wlo1", wired_device="enp4s0", wifi_connections=["MyWiFi"],
           gateway="192.168.8.1", domains=["a.com", "b.com"])
UNPLUGGED = net.DeviceInfo("enp4s0", 20, "unavailable")


class SummaryTest(unittest.TestCase):
    def check(self, summary, level, title, action=""):
        self.assertEqual((summary.level, summary.title, summary.action), (level, title, action))

    def test_first_run_and_broken_config(self):
        self.check(summarize(Config(), None), None, "尚未配置", SETTINGS)
        broken = summarize(Config(), None, "配置文件无法使用。")
        self.check(broken, False, "需要重新配置", SETTINGS)
        self.assertIn("配置文件无法使用。", broken.text)

    def test_waiting_for_first_status(self):
        self.check(summarize(Config(**CFG), None), None, "正在读取网络状态…")

    def test_applied(self):
        s = summarize(Config(**CFG, enabled=True), status())
        self.check(s, True, "分流已生效")
        self.assertEqual(s.text, "2 个域名经 MyWiFi 转发，其余流量走 enp4s0。")

    def test_lost_after_reconnect_offers_reapply(self):
        st = status(route_ok=False, dns_default_route=True)
        self.check(summarize(Config(**CFG, enabled=True), st), False, "分流已失效", REAPPLY)
        self.check(summarize(Config(**CFG, enabled=False), st), None, "分流未启用")

    def test_unresolvable_names_come_first(self):
        # 即使分流本身生效，列表外域名解析不了也要先提示
        st = status(wired=UNPLUGGED)
        self.check(summarize(Config(**CFG, enabled=True), st), False, "列表外的域名无法解析", RESTORE_DNS)

    def test_wifi_problems_warn_only_when_enabled(self):
        down = status(wifi=net.DeviceInfo("wlo1", 30, "disconnected"), on_split_wifi=False,
                      route_ok=False, dns_default_route=None)
        self.check(summarize(Config(**CFG, enabled=True), down), False, "WiFi 未连接")
        self.check(summarize(Config(**CFG, enabled=False), down), None, "WiFi 未连接")
        other = status(wifi=net.DeviceInfo("wlo1", 100, "connected", "Cafe"), on_split_wifi=False,
                       route_ok=False, dns_default_route=True)
        s = summarize(Config(**CFG, enabled=True), other)
        self.check(s, False, "当前 WiFi 不是分流连接")
        self.assertIn("Cafe", s.text)
