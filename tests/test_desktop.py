import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from split_route import desktop


class DesktopTest(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(desktop, "_update_database")
        self.update_database = patcher.start()
        self.addCleanup(patcher.stop)

    def test_install_writes_only_when_changed(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            paths = dict(desktop_path=root / "applications" / "local.SplitRoute.desktop",
                         icon_path=root / "icons" / "local.SplitRoute.svg")
            self.assertTrue(desktop.install(["/opt/split-route"], **paths))
            entry = paths["desktop_path"].read_text()
            self.assertIn("Exec=/opt/split-route\n", entry)
            self.assertIn("Icon=local.SplitRoute\n", entry)
            self.assertIn("StartupWMClass=local.SplitRoute\n", entry)
            self.assertEqual(paths["icon_path"].read_bytes(), desktop.bundled_icon().read_bytes())
            self.update_database.assert_called_once_with(paths["desktop_path"].parent)

            self.assertFalse(desktop.install(["/opt/split-route"], **paths))  # 没变就不写
            self.update_database.assert_called_once()

            self.assertTrue(desktop.install(["/home/a b/split-route"], **paths))  # 程序换了位置
            self.assertIn('Exec="/home/a b/split-route"\n', paths["desktop_path"].read_text())

    def test_file_icon_only_when_frozen(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            paths = dict(desktop_path=root / "a.desktop", icon_path=root / "a.svg")
            with mock.patch.object(desktop, "set_file_icon", return_value=True) as file_icon:
                desktop.install(["/opt/split-route"], **paths)
                file_icon.assert_not_called()
                with mock.patch.object(desktop.sys, "frozen", True, create=True):
                    self.assertTrue(desktop.install(["/opt/split-route"], **paths))
                file_icon.assert_called_once_with("/opt/split-route", paths["icon_path"])


if __name__ == "__main__":
    unittest.main()
