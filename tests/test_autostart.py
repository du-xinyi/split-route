import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from split_route import autostart


class AutostartTest(unittest.TestCase):
    def test_enable_and_disable(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "autostart" / "local.SplitRoute.desktop"
            self.assertFalse(autostart.is_enabled(path))
            with mock.patch.object(autostart, "command", return_value=["/opt/split-route"]):
                autostart.set_enabled(True, path)
            self.assertTrue(autostart.is_enabled(path))
            self.assertIn("Exec=/opt/split-route --hidden\n", path.read_text())
            autostart.set_enabled(False, path)
            self.assertFalse(path.exists())
            autostart.set_enabled(False, path)  # 已经关闭时不报错

    def test_refresh_follows_this_copy(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "a.desktop"
            self.assertFalse(autostart.refresh(path))  # 没开启时不创建
            self.assertFalse(path.exists())
            with mock.patch.object(autostart, "command", return_value=["/old/split-route"]):
                autostart.set_enabled(True, path)
            with mock.patch.object(autostart, "command", return_value=["/new/split-route"]):
                self.assertTrue(autostart.refresh(path))
                self.assertIn("Exec=/new/split-route --hidden\n", path.read_text())
                self.assertFalse(autostart.refresh(path))
            path.write_text("[Desktop Entry]\nExec=/old/split-route\nHidden=true\n")
            self.assertFalse(autostart.refresh(path))  # 在桌面设置里关掉的不动

    def test_disabled_in_desktop_settings(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "a.desktop"
            for line in ("Hidden=true", "X-GNOME-Autostart-enabled=false"):
                path.write_text(f"[Desktop Entry]\nExec=x\n{line}\n")
                self.assertFalse(autostart.is_enabled(path), line)

    def test_exec_quoting(self):
        entry = autostart.desktop_entry(['/home/a b/split-route.py'])
        self.assertIn('Exec="/home/a b/split-route.py" --hidden\n', entry)
        entry = autostart.desktop_entry(['/tmp/$x"y/100%'])
        self.assertIn('Exec="/tmp/\\$x\\"y/100%%" --hidden\n', entry)

    def test_command_runs_this_copy(self):
        cmd = autostart.command()
        self.assertEqual(len(cmd), 1)
        self.assertTrue(Path(cmd[0]).name == "split-route.py" and Path(cmd[0]).exists())


if __name__ == "__main__":
    unittest.main()
