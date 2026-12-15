"""Mouse-only Raw Input and HID capability discovery. Runs on the input thread."""
import ctypes as C
from ctypes import wintypes as W
from dataclasses import replace
import threading
import queue

from mousechord.devices import describe, raw_edges
from mousechord.winio import user, kernel, api, close, get_module, now

U, H, P = W.UINT, W.HANDLE, C.c_void_p
HID = C.WinDLL("hid")
INVALID = 0xffffffff


class DeviceEntry(C.Structure):
    _fields_ = [("handle", H), ("kind", U)]


class Registration(C.Structure):
    _fields_ = [("page", W.WORD), ("usage", W.WORD), ("flags", U), ("target", H)]


class Header(C.Structure):
    _fields_ = [("kind", U), ("size", U), ("device", H), ("param", C.c_size_t)]


class Packet(C.Structure):
    _fields_ = [("header", Header), ("mode", W.WORD), ("padding", W.WORD),
                ("buttons", W.WORD), ("delta", C.c_short), ("bits", U),
                ("dx", W.LONG), ("dy", W.LONG), ("extra", U)]


get_list = api(user, "GetRawInputDeviceList", U, P, C.POINTER(U), U)
info = api(user, "GetRawInputDeviceInfoW", U, H, U, P, C.POINTER(U))
register = api(user, "RegisterRawInputDevices", W.BOOL, P, U, U)
get_data = api(user, "GetRawInputData", U, H, U, P, C.POINTER(U), U)
open_device = api(kernel, "CreateFileW", H, W.LPCWSTR, U, U, P, U, U, H)
product_name = api(HID, "HidD_GetProductString", C.c_ubyte, H, P, U)
preparsed = api(HID, "HidD_GetPreparsedData", C.c_ubyte, H, C.POINTER(P))
release = api(HID, "HidD_FreePreparsedData", C.c_ubyte, P)
caps = api(HID, "HidP_GetCaps", W.LONG, P, P)
button_caps = api(HID, "HidP_GetButtonCaps", W.LONG, C.c_int, P, P, P)
value_caps = api(HID, "HidP_GetValueCaps", W.LONG, C.c_int, P, P, P)
default = api(user, "DefWindowProcW", C.c_ssize_t, H, U, C.c_size_t, C.c_ssize_t)


def usages(data, fn, count):
    # Both HIDP_BUTTON_CAPS and HIDP_VALUE_CAPS are 72 bytes. The range
    # union starts at byte 56 and IsRange is at byte 12 in both structures.
    if not 0 < count <= 4096:
        return set()
    records = (W.WORD * 36 * count)()
    size = W.WORD(count)
    if fn(0, records, C.byref(size), data) < 0:
        return set()
    result = set()
    for rec in records[:size.value]:
        page, start = rec[0], rec[28]
        end = rec[29] if rec[6] & 255 else start
        if page in (1, 9, 12) and 0 <= end-start <= 4095:
            result.update((page, i) for i in range(start, end+1))
    return result


def hid_details(path):
    handle = open_device(path, 0, 3, None, 3, 0, None)
    if not handle or handle == H(-1).value:
        return "", (), set()
    data = P()
    try:
        label = C.create_unicode_buffer(256)
        name = label.value if product_name(handle, label, C.sizeof(label)) else ""
        fields = (W.WORD * 32)()
        if not preparsed(handle, C.byref(data)) or caps(data, fields) < 0:
            return name, (), set()
        buttons = usages(data, button_caps, fields[23])
        return name, tuple(n for page,n in buttons if page == 9), usages(data, value_caps, fields[24])
    finally:
        if data:
            release(data)
        close(handle)


def inventory():
    for _ in range(3):
        n = U()
        if get_list(None, C.byref(n), C.sizeof(DeviceEntry)) == INVALID:
            continue
        items = (DeviceEntry*n.value)()
        size = get_list(items, C.byref(n), C.sizeof(DeviceEntry))
        if size != INVALID:
            break
    else:
        raise C.WinError(C.get_last_error())
    devices = []
    for item in items[:size]:
        if item.kind != 0 or not item.handle:
            continue
        h = item.handle
        n = U()
        info(h, 0x20000007, None, C.byref(n))  # RIDI_DEVICENAME
        if not 0 < n.value < 32768:
            continue
        path = C.create_unicode_buffer(n.value+1)
        if info(h, 0x20000007, path, C.byref(n)) == INVALID or not path.value:
            continue
        details = (U*8)()
        details[0] = n.value = C.sizeof(details)
        if info(h, 0x2000000b, details, C.byref(n)) == INVALID:
            continue
        product, buttons, axes = hid_details(path.value)
        wheel = (1, 0x38) in axes if axes else None
        tilt = bool(details[5]) or (12, 0x238) in axes
        devices.append(describe(h, path.value, details[3], tilt, product, buttons, wheel))
    return sorted(devices, key=lambda d: (d.name.casefold(), d.key))


class Listener:
    def __init__(self, runtime):
        from mousechord.desktop import new_window
        self.runtime = runtime
        self.items = {}
        self.bits = {}
        self.events = queue.SimpleQueue()
        self.pending = False
        self.again = False
        self.closed = threading.Event()
        self.target = new_window(0, "STATIC", "MouseChord Raw Input", 0, 0, 0, 0, 0,
                                 H(-3), None, get_module(None), None)
        entry = Registration(1, 2, 0x2100, self.target)  # INPUTSINK | DEVNOTIFY
        if not self.target or not register(C.byref(entry), 1, C.sizeof(entry)):
            err = C.get_last_error()
            if self.target:
                user.DestroyWindow(H(self.target))
            raise C.WinError(err)
        self.scan()

    def scan(self):
        if self.pending:
            self.again = True
            return
        self.pending = True

        def read():
            try:
                result = inventory()
            except Exception as exc:
                result = str(exc)
            if not self.closed.is_set():
                self.events.put(result)
                from mousechord.winio import post
                post(self.runtime.tid, 0x8004, 0, 0)
        threading.Thread(target=read, daemon=True).start()

    def complete(self):
        result = self.events.get_nowait()
        self.pending = False
        if self.again:
            self.again = False
            self.scan()
            return
        if isinstance(result, str):
            self.runtime.status.put(("notice", "Mouse scan failed. " + result))
            return
        old = self.items
        self.items = {m.handle: m for m in result}
        if self.items != old:
            self.bits.clear()
            self.runtime.rebuild()
        self.runtime.status.put(("devices", result))

    def receive(self, msg):
        packet = Packet()
        length = U(C.sizeof(packet))
        try:
            if get_data(msg.lParam, 0x10000003, C.byref(packet), C.byref(length),
                        C.sizeof(Header)) != C.sizeof(packet):
                return
            h = packet.header.device
            if packet.header.kind:
                return
            if h not in self.items:
                if h and not self.pending:
                    self.scan()
                return
            t = now()
            mouse = self.items[h]
            route = self.runtime.route
            if packet.dx or packet.dy:
                if route:
                    route.motion(h, packet.dx, packet.dy, bool(packet.mode & 1))
                if self.runtime.identify_until > t:
                    self.runtime.identified(mouse.key)
            if not packet.buttons and not (packet.bits or self.bits.get(h)):
                return
            previous = self.bits.get(h, 0)
            self.bits[h] = packet.bits
            for b, pressed in raw_edges(packet.buttons, packet.delta, packet.bits, previous):
                if b not in mouse.controls and pressed:
                    if b.startswith("Wheel"):
                        mouse = replace(mouse, **{"wheel" if b in ("WheelUp", "WheelDown") else "tilt": True})
                    else:
                        mouse = replace(mouse, buttons=mouse.buttons+(b,))
                    self.items[h] = mouse
                    self.runtime.status.put(("devices", list(self.items.values())))
                if pressed and self.runtime.identify_until > t:
                    self.runtime.identified(mouse.key)
                self.runtime.raw_button(mouse, b, pressed, t)
        finally:
            if msg.wParam == 0:
                default(msg.hWnd, msg.message, msg.wParam, msg.lParam)

    def close(self):
        from mousechord.desktop import destroy_window
        self.closed.set()
        entry = Registration(1, 2, 1, None)
        register(C.byref(entry), 1, C.sizeof(entry))
        destroy_window(self.target)
