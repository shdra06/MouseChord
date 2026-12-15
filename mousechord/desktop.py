"""Windows notification area and optional launch at sign-in. No writes on import."""
import ctypes as C
from ctypes import wintypes as W
from pathlib import Path
import queue
import subprocess
import sys
import winreg

from mousechord.winio import HANDLE, LP, PTR, api, get_module, user

RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
NAME = "MouseChord"
CLASS = "MouseChord.NotificationHost.v1"
CALLBACK, RESTORE = 0x8051, 0x8052


def startup_command():
    exe = Path(sys.executable).resolve()
    args = [str(exe)]
    if not getattr(sys, "frozen", False):
        pythonw = exe.with_name("pythonw.exe")
        if pythonw.is_file():
            args[0] = str(pythonw)
        args.append(str(Path(__file__).resolve().parent.parent / "launch.pyw"))
    return subprocess.list2cmdline([*args, "--tray"])


def startup_entry():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN) as k:
            return winreg.QueryValueEx(k, NAME)[0]
    except FileNotFoundError:
        return ""


def set_startup(enabled):
    command = startup_command()
    if enabled and len(command.encode("utf-16-le")) // 2 >= 260:
        raise ValueError("Move MouseChord to a shorter path before enabling startup.")
    if not enabled and not startup_entry():
        return
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN, 0, winreg.KEY_SET_VALUE) as k:
        if enabled:
            winreg.SetValueEx(k, NAME, 0, winreg.REG_SZ, command)
        else:
            winreg.DeleteValue(k, NAME)


PROC = C.WINFUNCTYPE(LP, HANDLE, W.UINT, PTR, LP)


class WindowClass(C.Structure):
    _fields_ = [("style", W.UINT), ("proc", PROC), ("class_extra", C.c_int),
                ("window_extra", C.c_int), ("instance", HANDLE), ("icon", HANDLE),
                ("cursor", HANDLE), ("background", HANDLE), ("menu", W.LPCWSTR),
                ("name", W.LPCWSTR)]


class Notification(C.Structure):
    _fields_ = [("size", W.DWORD), ("window", HANDLE), ("id", W.UINT),
                ("flags", W.UINT), ("message", W.UINT), ("icon", HANDLE),
                ("tip", W.WCHAR * 128), ("state", W.DWORD), ("mask", W.DWORD),
                ("info", W.WCHAR * 256), ("version", W.UINT), ("title", W.WCHAR * 64),
                ("info_flags", W.DWORD), ("guid", C.c_byte * 16), ("balloon", HANDLE)]


notify = api(C.WinDLL("shell32"), "Shell_NotifyIconW", W.BOOL, W.DWORD, C.POINTER(Notification))
register_class = api(user, "RegisterClassW", W.ATOM, C.POINTER(WindowClass))
remove_class = api(user, "UnregisterClassW", W.BOOL, W.LPCWSTR, HANDLE)
new_window = api(user, "CreateWindowExW", HANDLE, W.DWORD, W.LPCWSTR, W.LPCWSTR,
                 W.DWORD, C.c_int, C.c_int, C.c_int, C.c_int, HANDLE, HANDLE, HANDLE, HANDLE)
destroy_window = api(user, "DestroyWindow", W.BOOL, HANDLE)
default = api(user, "DefWindowProcW", LP, HANDLE, W.UINT, PTR, LP)
find = api(user, "FindWindowW", HANDLE, W.LPCWSTR, W.LPCWSTR)
signal = api(user, "PostMessageW", W.BOOL, HANDLE, W.UINT, PTR, LP)
register_message = api(user, "RegisterWindowMessageW", W.UINT, W.LPCWSTR)
new_menu = api(user, "CreatePopupMenu", HANDLE)
append = api(user, "AppendMenuW", W.BOOL, HANDLE, W.UINT, PTR, W.LPCWSTR)
show_menu = api(user, "TrackPopupMenu", C.c_int, HANDLE, W.UINT, C.c_int, C.c_int,
                C.c_int, HANDLE, HANDLE)
destroy_menu = api(user, "DestroyMenu", W.BOOL, HANDLE)
activate = api(user, "SetForegroundWindow", W.BOOL, HANDLE)
position = api(user, "GetCursorPos", W.BOOL, C.POINTER(W.POINT))
new_icon = api(user, "CreateIcon", HANDLE, HANDLE, C.c_int, C.c_int,
               W.BYTE, W.BYTE, C.c_char_p, C.c_char_p)
destroy_icon = api(user, "DestroyIcon", W.BOOL, HANDLE)


def show_existing():
    hwnd = find(CLASS, None)
    return bool(hwnd and signal(hwnd, RESTORE, 0, 0))


def icon_pixels(active):
    # Bottom-up 32-bit BGRA circle with a divided mouse silhouette.
    pixels = bytearray()
    for y in reversed(range(32)):
        for x in range(32):
            r = (x-15.5)**2 + (y-15.5)**2
            color = (255, 89, 90, 255) if active else (128, 112, 103, 255)
            if (x-15.5)**2 + (y-min(19, max(12, y)))**2 <= 49:
                if y not in (14, 15) and (y > 15 or x not in (15, 16)):
                    color = (255, 255, 255, 255)
            pixels.extend(color if r <= 237 else (0, 0, 0, 0))
    return bytes(pixels)


def icon(active):
    return new_icon(get_module(None), 32, 32, 1, 32, bytes(128), icon_pixels(active))


class Tray:
    """Tk's message pump services this invisible top-level Win32 window."""
    def __init__(self):
        self.commands = queue.SimpleQueue()
        self.active = self.startup = self.visible = False
        self.hwnd = None
        self.icons = []
        self.instance = get_module(None)
        self.restart = register_message("TaskbarCreated")
        self.proc = PROC(self.dispatch)
        wc = WindowClass(proc=self.proc, instance=self.instance, name=CLASS)
        if not register_class(C.byref(wc)):
            raise C.WinError(C.get_last_error())
        try:
            self.hwnd = new_window(0x80, CLASS, NAME, 0, 0, 0, 0, 0,
                                   None, None, self.instance, None)
            if not self.hwnd:
                raise C.WinError(C.get_last_error())
            self.icons = [icon(False), icon(True)]
            if not all(self.icons):
                raise C.WinError(C.get_last_error())
            self.data = Notification(size=C.sizeof(Notification), window=self.hwnd, id=1,
                                     flags=7, message=CALLBACK)
            self.update(False, False)
        except Exception:
            self.close()
            raise

    def update(self, active, startup):
        self.active, self.startup = active, startup
        self.data.icon = self.icons[int(active)]
        self.data.tip = "MouseChord  •  " + ("Active" if active else "Paused")
        action = 1 if self.visible else 0
        self.visible = bool(notify(action, C.byref(self.data)) or
                            notify(1-action, C.byref(self.data)))
        return self.visible

    def popup(self):
        menu = new_menu()
        if not menu:
            return
        try:
            append(menu, 0, 1, "Open MouseChord")
            append(menu, 0, 2, "Pause bindings" if self.active else "Enable bindings")
            append(menu, 8 if self.startup else 0, 3, "Start with Windows")
            append(menu, 0x800, 0, None)
            append(menu, 0, 4, "Quit MouseChord")
            pt = W.POINT()
            position(C.byref(pt))
            activate(self.hwnd)
            choice = show_menu(menu, 0x102, pt.x, pt.y, 0, self.hwnd, None)
            signal(self.hwnd, 0, 0, 0)
            if 1 <= choice <= 4:
                self.commands.put(("open", "pause", "startup", "quit")[choice-1])
        finally:
            destroy_menu(menu)

    def dispatch(self, hwnd, msg, wp, lp):
        if msg == RESTORE or (msg == CALLBACK and lp in (0x202, 0x203)):
            self.commands.put("open")
        elif msg == CALLBACK and lp == 0x205:
            self.popup()
        elif msg == 0x218 and wp in (7, 18):  # WM_POWERBROADCAST resume
            self.commands.put("resume")
        elif self.restart and msg == self.restart:
            self.visible = False
            self.commands.put("restart")
        else:
            return default(hwnd, msg, wp, lp)
        return 0

    def close(self):
        if self.hwnd:
            if hasattr(self, "data"):
                notify(2, C.byref(self.data))
            destroy_window(self.hwnd)
            self.hwnd = None
        self.visible = False
        remove_class(CLASS, self.instance)
        for h in self.icons:
            if h:
                destroy_icon(h)
        self.icons.clear()
