"""Desktop lifecycle tests never change the runner's login configuration."""
import ctypes
import sys
import unittest
from unittest.mock import patch

if sys.platform == "win32":
    from mousechord import desktop


@unittest.skipUnless(sys.platform == "win32", "Windows notification area")
class DesktopTests(unittest.TestCase):
    def test_notification_size(self):
        self.assertEqual(ctypes.sizeof(desktop.Notification),
                         976 if ctypes.sizeof(ctypes.c_void_p) == 8 else 956)

    def test_startup_uses_current_executable(self):
        with patch.object(sys, 'frozen', True, create=True), \
                patch.object(sys, 'executable', r'C:\Program Files\MouseChord\MouseChord.exe'):
            self.assertEqual(desktop.startup_command(),
                             r'"C:\Program Files\MouseChord\MouseChord.exe" --tray')

    def test_toggle_current_user_only(self):
        with patch.object(desktop, 'winreg') as reg, \
                patch.object(desktop, 'startup_command', return_value="editor.exe --tray"):
            desktop.set_startup(True)
            key = reg.CreateKeyEx.return_value.__enter__.return_value
            reg.CreateKeyEx.assert_called_once_with(reg.HKEY_CURRENT_USER, desktop.RUN, 0, reg.KEY_SET_VALUE)
            reg.SetValueEx.assert_called_once_with(key, desktop.NAME, 0, reg.REG_SZ, "editor.exe --tray")
            reg.QueryValueEx.return_value = ("editor.exe --tray", 1)
            desktop.set_startup(False)
            reg.DeleteValue.assert_called_once_with(key, desktop.NAME)

    def test_overlong_startup_rejected(self):
        with patch.object(desktop, 'startup_command', return_value="A"*261):
            with self.assertRaises(ValueError):
                desktop.set_startup(True)

    def test_tray_lifecycle_and_restart(self):
        # Native hidden window & icon handles, mocked Explorer only.
        import os
        test_class = f"{desktop.CLASS}.test.{os.getpid()}"
        with patch.object(desktop, 'CLASS', test_class), \
                patch.object(desktop, 'notify', return_value=True) as shell:
            tray = desktop.Tray()
            try:
                self.assertTrue(tray.visible)
                self.assertEqual(desktop.find(test_class, None), tray.hwnd)
                tray.dispatch(tray.hwnd, desktop.RESTORE, 0, 0)
                self.assertEqual(tray.commands.get_nowait(), "open")
                tray.dispatch(tray.hwnd, 0x218, 7, 0)
                self.assertEqual(tray.commands.get_nowait(), "resume")
                tray.update(True, False)
                self.assertEqual(shell.call_args.args[0], 1)
                tray.dispatch(tray.hwnd, tray.restart, 0, 0)
                self.assertEqual(tray.commands.get_nowait(), "restart")
                tray.update(True, False)
                self.assertEqual(shell.call_args.args[0], 0)
            finally:
                tray.close()
            self.assertEqual(shell.call_args.args[0], 2)
            self.assertFalse(desktop.find(test_class, None))

    def test_explorer_unavailable(self):
        with patch.object(desktop, "notify", return_value=False):
            tray = desktop.Tray()
            try:
                self.assertFalse(tray.visible)
            finally:
                tray.close()
