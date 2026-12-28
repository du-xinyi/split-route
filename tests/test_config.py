import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from split_route.config import Config, ConfigError, load, load_or_reset, save


class ConfigTest(unittest.TestCase):
    def test_new_install_requires_network_settings(self):
        with TemporaryDirectory() as directory:
            cfg = load(Path(directory) / "config.json")
        self.assertFalse(cfg.configured)
        self.assertFalse(cfg.enabled)
        self.assertEqual(cfg.wifi_connections, [])

    def test_default_domains_include_persona(self):
        self.assertIn("withpersona.com", Config().domains)

    def test_existing_profile_survives_save(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_text(json.dumps({
                "wifi_device": "wifi1", "wired_device": "eth2",
                "wifi_connections": ["Office", "Lab: WiFi"], "gateway": "192.0.2.1",
                "fakeip_cidr": "198.19.0.0/16", "domains": ["example.com"], "enabled": True,
            }))
            cfg = load(path)
            self.assertTrue(cfg.configured)
            self.assertEqual(cfg.domains, ["example.com"])
            self.assertEqual(cfg.wifi_connections, ["Office", "Lab: WiFi"])
            self.assertTrue(cfg.enabled)
            save(cfg, path)
            self.assertEqual(load(path), cfg)

    def test_retired_auto_keep_key_is_ignored(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_text(json.dumps({"enabled": True, "auto_keep": False}))
            cfg = load(path)
            self.assertTrue(cfg.enabled)
            save(cfg, path)
            self.assertNotIn("auto_keep", json.loads(path.read_text()))

    def test_unusable_file_is_rejected(self):
        cases = {
            "{not json": "JSON 语法错误",
            "[]": "JSON 对象",
            '{"domains": "example.com"}': "domains 应当是 字符串列表",
            '{"wifi_connections": [1]}': "wifi_connections 应当是 字符串列表",
            '{"enabled": "yes"}': "enabled 应当是 true 或 false",
            '{"gateway": null}': "gateway 应当是 字符串",
        }
        with TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            for text, message in cases.items():
                path.write_text(text)
                with self.assertRaisesRegex(ConfigError, message):
                    load(path)
            path.write_bytes(b"\xff\xfe")
            with self.assertRaisesRegex(ConfigError, "UTF-8"):
                load(path)

    def test_unusable_file_is_set_aside_not_overwritten(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_text('{"domains": ["example.com"], "enabled": 1}')
            cfg, problem = load_or_reset(path)
            self.assertEqual(cfg, Config())
            self.assertIn("enabled", problem)
            self.assertIn("config.json.bad", problem)
            save(cfg, path)
            self.assertIn("example.com", (Path(directory) / "config.json.bad").read_text())

    def test_usable_file_reports_no_problem(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            self.assertEqual(load_or_reset(path), (Config(), ""))
            path.write_text('{"gateway": "192.0.2.1", "unknown_key": 1}')
            cfg, problem = load_or_reset(path)
            self.assertEqual((cfg.gateway, problem), ("192.0.2.1", ""))
            self.assertTrue(path.exists())


class IconTest(unittest.TestCase):
    def test_icon_keeps_the_colours_that_get_swapped_per_state(self):
        from split_route.theme import ICON_COLORS
        svg = (Path(__file__).resolve().parent.parent / "assets" / "icon.svg").read_text(encoding="utf-8")
        for colour in ICON_COLORS[True]:
            self.assertIn(colour, svg)
