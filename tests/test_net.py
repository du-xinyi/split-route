import unittest

from split_route import net
from split_route.config import Config


class CommandEnvTest(unittest.TestCase):
    def test_keeps_non_ascii_connection_names(self):
        # LC_ALL=C 会让 nmcli 把“有线连接 1”输出成“???? 1”
        env = net._command_env()
        self.assertEqual(env["LC_ALL"], "C.UTF-8")
        self.assertNotIn("LANGUAGE", env)


class StateTextTest(unittest.TestCase):
    def test_translates_nm_state_codes(self):
        self.assertEqual(net.state_text(net.DeviceInfo("eth0", 20, "unavailable"), wired=True), "未插网线")
        self.assertEqual(net.state_text(net.DeviceInfo("wlan0", 20, "unavailable")), "不可用")
        self.assertEqual(net.state_text(net.DeviceInfo("wlan0", 30, "disconnected")), "未连接")
        self.assertEqual(net.state_text(net.DeviceInfo("wlan0", 70, "connecting (getting IP configuration)")), "正在连接")
        self.assertEqual(net.state_text(net.DeviceInfo("wlan9")), "不存在")


class ParseTest(unittest.TestCase):
    def test_parse_kv(self):
        kv = net.parse_kv("GENERAL.STATE:100 (connected)\nGENERAL.CONNECTION:MyWiFi\n"
                          "IP4.ADDRESS[1]:192.168.8.130/24\nIP4.GATEWAY:192.168.8.1\n")
        self.assertEqual(kv["GENERAL.CONNECTION"], "MyWiFi")
        self.assertEqual(kv["IP4.ADDRESS[1]"], "192.168.8.130/24")

    def test_parse_link_values(self):
        self.assertEqual(net.parse_link_values("Link 3 (wlo1): lan ~anthropic.com ~x.com\n"),
                         ["lan", "~anthropic.com", "~x.com"])
        self.assertEqual(net.parse_link_values("Link 2 (enp4s0):\n"), [])
        self.assertEqual(net.parse_link_values("Link 3 (wlo1): no\n"), ["no"])
        wrapped = ("Link 3 (wlo1): ~anthropic.com ~claude.ai\n"
                   "        ~google.com ~x.com\n"
                   "        ~t.co\n")
        self.assertEqual(net.parse_link_values(wrapped),
                         ["~anthropic.com", "~claude.ai", "~google.com", "~x.com", "~t.co"])

    def test_parse_dhcp_domains(self):
        out = ("DHCP4.OPTION[4]:dhcp_server_identifier = 192.168.8.1\n"
               "DHCP4.OPTION[5]:domain_name = lan\n"
               "DHCP4.OPTION[6]:domain_search = lan corp.example\n"
               "DHCP4.OPTION[12]:requested_domain_name = 1\n")
        self.assertEqual(net.parse_dhcp_domains(out), ["lan", "corp.example"])

    def test_parse_resolve(self):
        out = ("www.google.com: 198.18.240.90                -- link: wlo1\n"
               "                198.18.240.91                -- link: wlo1\n"
               "                2001:db8::1                  -- link: wlo1\n")
        self.assertEqual(net.parse_resolve(out), (["198.18.240.90", "198.18.240.91"], "wlo1"))

    def test_normalize_domains(self):
        good, bad = net.normalize_domains("Google.com\n~x.com, *.twimg.com\n.t.co\nx.com\nbad_domain\n\n")
        self.assertEqual(good, ["google.com", "x.com", "twimg.com", "t.co"])
        self.assertEqual(bad, ["bad_domain"])

    def test_build_dns_search_keeps_profile_and_dedups(self):
        self.assertEqual(net.build_dns_search(["corp", "~x.com"], ["x.com", "t.co"]),
                         ["corp", "~x.com", "~t.co"])

    def test_with_catchall(self):
        self.assertEqual(net.with_catchall([]), ["~."])
        self.assertEqual(net.with_catchall(["lan"]), ["lan", "~."])
        self.assertEqual(net.with_catchall(["lan", "~."]), ["lan", "~."])

    def test_in_cidr(self):
        self.assertTrue(net.in_cidr("198.19.255.1", "198.18.0.0/15"))
        self.assertFalse(net.in_cidr("198.20.0.1", "198.18.0.0/15"))
        self.assertFalse(net.in_cidr("nope", "198.18.0.0/15"))


def status(**kw):
    base = dict(
        wifi=net.DeviceInfo("wlo1", 100, "connected", "MyWiFi"),
        wired=net.DeviceInfo("enp4s0", 100, "connected", "Wired"),
        on_split_wifi=True, default_dev="enp4s0", default_gw="192.168.31.1",
        route_ok=True, route_desc="", missing_domains=[], dns_default_route=False,
        wired_catchall=True,
    )
    base.update(kw)
    return net.Status(**base)


class MaintainPlanTest(unittest.TestCase):
    def labels(self, cfg, st):
        return [label for label, _ in net.maintain_plan(cfg, st)]

    def test_nothing_when_in_sync(self):
        self.assertEqual(self.labels(Config(enabled=True), status()), [])

    def test_reapply_after_reconnect(self):
        st = status(route_ok=False, missing_domains=["x.com"], dns_default_route=True)
        self.assertEqual(self.labels(Config(enabled=True), st), ["重新应用分流"])

    def test_catchall_after_wire_replugged(self):
        st = status(dns_default_route=True, wired_catchall=False)
        self.assertEqual(self.labels(Config(enabled=True), st), ["有线已连接，列表外域名改走有线 DNS"])

    def test_nothing_when_wire_unplugged(self):
        # 拔掉网线后由 NM 把 DNS 交还 WiFi，不需要（也不应该）调用需要授权的命令
        st = status(wired=net.DeviceInfo("enp4s0", 20, "unavailable"), dns_default_route=True,
                    wired_catchall=False)
        self.assertEqual(self.labels(Config(enabled=True), st), [])
        self.assertEqual(self.labels(Config(enabled=False), st), [])

    def test_no_action_when_disabled(self):
        st = status(route_ok=False, dns_default_route=True, wired_catchall=False)
        self.assertEqual(self.labels(Config(enabled=False), st), [])

    def test_other_wifi(self):
        st = status(on_split_wifi=False, route_ok=False, dns_default_route=True, wired_catchall=False)
        self.assertEqual(self.labels(Config(enabled=True), st), [])

    def test_respects_dns_exclusive_off(self):
        st = status(dns_default_route=True, wired_catchall=False)
        self.assertEqual(self.labels(Config(enabled=True, dns_exclusive=False), st), [])


if __name__ == "__main__":
    unittest.main()
