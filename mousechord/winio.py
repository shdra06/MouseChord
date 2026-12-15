"""Windows input and output. No hooks are installed during import."""
import ctypes as C
from ctypes import wintypes as W
import os
import queue
import subprocess
import threading
import time

from mousechord.devices import Router, shared_profile
from mousechord.engine import Engine, MODS, PANIC, VK, WHEEL, keyboard_rules, shortcut

user = C.WinDLL("user32", use_last_error=True)
kernel = C.WinDLL("kernel32", use_last_error=True)
PTR = C.c_size_t
LP = C.c_ssize_t
HANDLE = W.HANDLE
DWORD = W.DWORD
UINT = W.UINT
HOOK = C.WINFUNCTYPE(LP, C.c_int, PTR, LP)


def api(lib, name, result, *args):
    fn = getattr(lib, name)
    fn.argtypes, fn.restype = args, result
    return fn


class Keyboard(C.Structure):
    _fields_ = [("vk", W.WORD), ("scan", W.WORD), ("flags", DWORD),
                ("time", DWORD), ("extra", PTR)]


class Mouse(C.Structure):
    _fields_ = [("x", W.LONG), ("y", W.LONG), ("data", DWORD),
                ("flags", DWORD), ("time", DWORD), ("extra", PTR)]


class Data(C.Union):
    _fields_ = [("key", Keyboard), ("mouse", Mouse)]


class Input(C.Structure):
    _fields_ = [("type", DWORD), ("data", Data)]


class MouseEvent(C.Structure):
    _fields_ = [("pt", W.POINT), ("data", DWORD), ("flags", DWORD),
                ("time", DWORD), ("extra", PTR)]


inject = api(user, "SendInput", UINT, UINT, C.POINTER(Input), C.c_int)
foreground = api(user, "GetForegroundWindow", HANDLE)
at_point = api(user, "WindowFromPoint", HANDLE, W.POINT)
ancestor = api(user, "GetAncestor", HANDLE, HANDLE, UINT)
class_name = api(user, "GetClassNameW", C.c_int, HANDLE, W.LPWSTR, C.c_int)
window_pid = api(user, "GetWindowThreadProcessId", DWORD, HANDLE, C.POINTER(DWORD))
open_process = api(kernel, "OpenProcess", HANDLE, DWORD, W.BOOL, DWORD)
image_name = api(kernel, "QueryFullProcessImageNameW", W.BOOL, HANDLE, DWORD,
                 W.LPWSTR, C.POINTER(DWORD))
close = api(kernel, "CloseHandle", W.BOOL, HANDLE)
get_module = api(kernel, "GetModuleHandleW", HANDLE, W.LPCWSTR)
install = api(user, "SetWindowsHookExW", HANDLE, C.c_int, HOOK, HANDLE, DWORD)
unhook = api(user, "UnhookWindowsHookEx", W.BOOL, HANDLE)
chain = api(user, "CallNextHookEx", LP, HANDLE, C.c_int, PTR, LP)
register = api(user, "RegisterHotKey", W.BOOL, HANDLE, C.c_int, UINT, UINT)
unregister = api(user, "UnregisterHotKey", W.BOOL, HANDLE, C.c_int)
set_timer = api(user, "SetTimer", PTR, HANDLE, PTR, UINT, HANDLE)
kill_timer = api(user, "KillTimer", W.BOOL, HANDLE, PTR)
get_message = api(user, "GetMessageW", C.c_int, C.POINTER(W.MSG), HANDLE, UINT, UINT)
post = api(user, "PostThreadMessageW", W.BOOL, DWORD, UINT, PTR, LP)
key_state = api(user, "GetAsyncKeyState", C.c_short, C.c_int)
mutex = api(kernel, "CreateMutexW", HANDLE, HANDLE, W.BOOL, W.LPCWSTR)


def one_instance():
    handle = mutex(None, False, r"Local\MouseChord.Editor")
    if not handle:
        raise C.WinError(C.get_last_error())
    if C.get_last_error() == 183:
        close(handle)
        return None
    return handle


def pid(hwnd):
    value = DWORD()
    window_pid(hwnd, C.byref(value))
    return value.value


def keep_native(button, point):
    # The first click must reach the editor/tray even when another app has focus.
    if button not in ("Left", "Right"):
        return False
    target = at_point(point)
    if not target:
        return False
    if pid(target) == os.getpid():
        return True
    buf = C.create_unicode_buffer(64)
    class_name(ancestor(target, 2) or target, buf, len(buf))
    return buf.value in ("Shell_TrayWnd", "Shell_SecondaryTrayWnd",
                         "NotifyIconOverflowWindow", "TopLevelWindowForOverflowXamlIsland")


def executable(process_id):
    handle = open_process(0x1000, False, process_id)
    if not handle:
        return "*"
    try:
        buf = C.create_unicode_buffer(1024)
        n = DWORD(len(buf))
        if image_name(handle, 0, buf, C.byref(n)):
            return os.path.basename(buf.value).lower()
        return "*"
    finally:
        close(handle)


def mods():
    return "+".join(m for m in MODS if key_state(VK[m]) & 0x8000 or
                    (m == "win" and key_state(92) & 0x8000))


def now():
    return time.monotonic_ns() // 1_000_000


def key(vk, up=False, scan=0):
    extended = 33 <= vk <= 40 or vk in (44, 45, 46, 91, 92, 93, 111, 144, 163, 165) or 166 <= vk <= 183
    flags = (4 if scan else int(extended)) | (2 if up else 0)
    return Input(1, Data(key=Keyboard(vk, scan, flags, 0, 0)))


def send(events):
    count = len(events)
    array = (Input * count)(*events)
    sent = inject(count, array, C.sizeof(Input))
    if sent != count:
        # Best effort cleanup if Windows accepted only part of a batch.
        for event in reversed(events[:sent]):
            if event.type == 1 and not event.data.key.flags & 2:
                event.data.key.flags |= 2
                inject(1, C.byref(event), C.sizeof(Input))
            elif event.type == 0 and event.data.mouse.flags in (2, 8, 32, 128):
                event.data.mouse.flags *= 2
                inject(1, C.byref(event), C.sizeof(Input))
        raise RuntimeError("Input blocked or incomplete. Check target app permissions.")


def keys(codes):
    send([key(k) for k in codes] + [key(k, True) for k in reversed(codes)])


def type_text(value):
    raw = value.encode("utf-16-le")
    events = []
    for i in range(0, len(raw), 2):
        unit = raw[i] + 256*raw[i+1]
        events.extend((key(0, False, unit), key(0, True, unit)))
    send(events)


def forward(button, down, delta):
    if button in WHEEL:
        flag = 0x1000 if button in WHEEL[2:] else 0x800
        send([Input(0, Data(mouse=Mouse(0, 0, delta, flag, 0, 0)))])
        return
    flag, data = {"Left": (2, 0), "Right": (8, 0), "Middle": (32, 0),
                  "Back": (128, 1), "Forward": (128, 2)}[button]
    send([Input(0, Data(mouse=Mouse(0, 0, data, flag if down else flag*2, 0, 0)))])


def click(button):
    if button in WHEEL:
        flag = 0x1000 if button in WHEEL[2:] else 0x800
        delta = 120 if button in ("WheelUp", "WheelRight") else -120
        send([Input(0, Data(mouse=Mouse(0, 0, delta, flag, 0, 0)))])
    else:
        flag, data = {"Left": (2, 0), "Right": (8, 0), "Middle": (32, 0),
                      "Back": (128, 1), "Forward": (128, 2)}[button]
        send([Input(0, Data(mouse=Mouse(0, 0, data, f, 0, 0)))
              for f in (flag, flag*2)])


def switcher():
    hwnd = foreground()
    buf = C.create_unicode_buffer(128)
    class_name(hwnd, buf, len(buf))
    if buf.value in ("MultitaskingViewFrame", "TaskSwitcherWnd"):
        if executable(pid(hwnd)) in ("explorer.exe", "shellexperiencehost.exe"):
            return hwnd
    return None


def switch(confirm, cancelled):
    # The Alt release commits a normal switch. Never blindly send Enter to a document.
    keys([18, 9])
    if confirm and not cancelled.wait(0.12):
        panel = switcher()
        if panel and not cancelled.wait(0.045) and switcher() == panel and not mods():
            keys([13])


def light(delta):
    # Only a parsed integer is interpolated into this fixed WMI query.
    script = (
        "$ErrorActionPreference='Stop';"
        "$m=Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness | "
        "Where-Object Active | Select-Object -First 1;"
        "if(!$m){exit 2};"
        "$w=Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods | "
        "Where-Object {$_.InstanceName -eq $m.InstanceName} | Select-Object -First 1;"
        f"$v=[Math]::Min(100,[Math]::Max(0,[int]$m.CurrentBrightness+({int(delta)})));"
        "$r=Invoke-CimMethod -InputObject $w -MethodName WmiSetBrightness "
        "-Arguments @{Timeout=[uint32]0;Brightness=[byte]$v};exit $r.ReturnValue"
    )
    shell = os.path.join(os.environ["SystemRoot"], "System32", "WindowsPowerShell",
                         "v1.0", "powershell.exe")
    result = subprocess.run([shell, "-NoProfile", "-NonInteractive", "-Command", script],
                            creationflags=subprocess.CREATE_NO_WINDOW, timeout=7,
                            capture_output=True)
    if result.returncode:
        raise RuntimeError("This display did not expose Windows WMI brightness controls.")


def play(steps, cancelled):
    held = []
    try:
        _play(steps, cancelled, held)
    finally:
        if held:
            send([key(code, True) for code in reversed(held)])


def _play(steps, cancelled, held):
    for cmd, arg in steps:
        if cancelled.is_set():
            break
        if not held and cmd in ("keys", "text", "switch", "confirm", "click", "down"):
            # Do not release physical modifiers or mix them into the output.
            deadline = now() + 1800
            while mods():
                if cancelled.wait(.01):
                    return
                if now() >= deadline:
                    raise RuntimeError("Release the modifier keys and try again.")
        if cancelled.is_set():
            break
        if cmd == "down":
            if arg not in held:
                held.append(arg)
            send([key(arg)])
        elif cmd == "up":
            send([key(arg, True)])
            held.remove(arg)
        elif cmd in ("switch", "confirm"):
            switch(cmd == "confirm", cancelled)
        elif cmd == "keys":
            keys(arg)
        elif cmd == "text":
            type_text(arg)
        elif cmd == "click":
            click(arg)
        elif cmd == "light":
            light(arg)
        elif cmd == "open":
            os.startfile(arg)
        elif cmd == "wait":
            cancelled.wait(arg/1000)


def decode(message, data):
    if message in (0x20a, 0x20e):
        delta = C.c_short(data >> 16).value
        return (("WheelUp" if delta > 0 else "WheelDown") if message == 0x20a
                else ("WheelRight" if delta > 0 else "WheelLeft")), True
    if message in (0x20b, 0x20c):
        return ("Back" if data >> 16 == 1 else "Forward"), message == 0x20b
    return {0x201: ("Left", True), 0x202: ("Left", False),
            0x204: ("Right", True), 0x205: ("Right", False),
            0x207: ("Middle", True), 0x208: ("Middle", False)}.get(message, (None, False))


def safe_in_editor(action):
    # Let people try switching, sound and brightness without typing into an
    # editable field, clicking a control or running a launcher by accident.
    return all(cmd in ("switch", "confirm", "light", "noop", "wait") or
               (cmd == "keys" and len(arg) == 1 and 173 <= arg[0] <= 179)
               for cmd, arg in action)


class Runtime:
    """One message pump owns all hook state. Only the worker sends input."""
    test = None

    def __init__(self):
        self.status = queue.SimpleQueue()
        self.commands = queue.SimpleQueue()
        self.tasks = queue.Queue(12)
        self.ready = threading.Event()
        self.token = threading.Event()
        self.closing = threading.Event()
        self.engine = None
        self.route = self.listener = None
        self.identify_until = 0
        self.last_seen = 0
        self.active = False
        self.registered = {}
        self.tid = 0
        self.context = None
        self.last_busy = -1000
        self.hook = self.timer = None
        self.callback = HOOK(self.mouse)
        self.thread = threading.Thread(target=self.pump, daemon=True)
        self.player = threading.Thread(target=self.worker, daemon=True)
        self.player.start()
        self.thread.start()

    def identify(self):
        self.identify_until = now() + 6000

    def identified(self, key):
        self.identify_until = 0
        self.status.put(("identified", key))

    def scan(self):
        if self.tid:
            post(self.tid, 0x8003, 0, 0)

    def rebuild(self):
        if self.route:
            old, self.route = self.route, None
            old.cancel(stop=True)
        if not self.active:
            return
        mice = list(self.listener.items.values()) if self.listener else []
        shared = shared_profile(self.config, mice)
        self.engine = Engine(shared or self.config, self.enqueue, self.notice)
        test = self.test
        if shared is None:
            # Preview never suppresses native input, so it must never replay it.
            native = (lambda *args: None) if test and not test.live else forward
            self.route = Router(self.config, mice, self.enqueue, native, self.notice)
        if test:
            test.reset_state()
            test.labels.clear()
            test.step = self.engine.c["step"]
            if self.route:
                for mouse in mice:
                    profile = "Custom" if mouse.key in self.config.get("devices", {}) else "Shared"
                    test.bind(self.route.engines[mouse.handle], f"{profile} · {mouse.key[:5]}")
                test.emit("Ready", "Device routing", "Different profiles. Gesture steps use device motion units.")
            else:
                profile = "Shared" if shared is self.config else "Custom"
                test.bind(self.engine, profile)
                test.emit("Ready", profile, f"Pointer input · {test.step} px per gesture step.")
            if not self.listener:
                test.emit("Warning", "Device discovery unavailable", "Standard buttons still use Windows mouse events.")
        self.schedule()

    def notice(self, message):
        self.status.put(("notice", message))

    def raw_button(self, mouse, button, pressed, t):
        if pressed and (button not in WHEEL or t-self.last_seen >= 80):
            self.last_seen = t
            self.status.put(("observed", (mouse.key, button)))
        test = self.test
        if test:
            point = W.POINT()
            user.GetCursorPos(C.byref(point))
            if not test.live and not ((mouse.handle,button) in test.raw_down or
                    (test.inside(point.x,point.y) and pid(foreground()) == os.getpid())):
                return
            test.hardware(mouse, button, pressed, mouse.key in self.config.get("devices", {}))
        route = self.route
        if not self.active or not (route or button.startswith("Button")):
            return
        current = self.check_focus()
        if button.startswith("Button") or (route and button in route.transparent):
            process = pid(current)
            if not pressed or not self.identify_until or self.identify_until < t:
                engine = route.engines[mouse.handle] if route else self.engine
                app = executable(process) if engine.profiles.keys() - {"*"} else "*"
                if route:
                    pos = route.position.get(mouse.handle, (0, 0))
                else:
                    point = W.POINT()
                    user.GetCursorPos(C.byref(point))
                    pos = point.x, point.y
                modifiers = mods() if pressed else ""
                if test:
                    app = test.app if not test.live else executable(process)
                    if button.startswith("Button"):
                        test.input(button, pressed, t, point.x, point.y, app, modifiers)
                engine.event(button, pressed, t, *pos, app, modifiers)
        elif button in route.intercept or button in route.chords or route.waiting:
            route.raw(mouse.handle, button, pressed, t)
        self.schedule()

    def request(self, config, test=None, ending=None):
        if not self.ready.wait(2) or not self.thread.is_alive():
            raise RuntimeError("The input service is unavailable. Restart MouseChord.")
        self.commands.put((config, test, ending))
        if not post(self.tid, 0x8001, 0, 0):
            raise C.WinError(C.get_last_error())

    def stop(self):
        self.closing.set()
        self.token.set()
        if self.tid:
            post(self.tid, 0x12, 0, 0)
        self.thread.join(1)
        self.player.join(1)  # Let cancelled playback release held keys before exit.

    def enqueue(self, action):
        if self.closing.is_set() or self.token.is_set():
            return
        test = self.test
        if test and not test.live:
            return
        try:
            target = foreground()
            if pid(target) == os.getpid() and not safe_in_editor(action):
                if test:
                    test.emit("Blocked", "Editor protection", "Try this action with another app in front. No input sent.")
                self.notice("Binding recognized. Switch to another app to run this action safely.")
                return
            self.tasks.put_nowait((self.token, action, now(), target))
        except queue.Full:
            if test:
                test.emit("Skipped", "Playback queue full", "Wait for the current macro to finish.")
            if now() - self.last_busy >= 1000:
                self.last_busy = now()
                self.status.put(("notice", "Busy. Wait for the current macro to finish."))

    def worker(self):
        while not self.closing.is_set():
            try:
                token, action, created, target = self.tasks.get(timeout=.5)
            except queue.Empty:
                continue
            test = self.test if token is self.token else None
            name = test.labels.get(id(action), "Input action") if test else ""
            if token.is_set():
                continue
            if now() - created > 800 or foreground() != target:
                if test:
                    test.emit("Skipped", name, "Queued over 800 ms." if now()-created>800
                              else "The foreground window changed before playback.")
                continue
            try:
                play(action, token)
                if not token.is_set():
                    names = {VK[k]:v for k,v in (("volumeup","Volume up"),("volumedown","Volume down"),
                                                  ("mute","Mute"),("play","Play / pause"))}
                    cmd, arg = action[0]
                    label = {"confirm":"Switch apps", "switch":"Switch apps", "light":"Brightness",
                             "noop":"Input disabled"}.get(cmd, "Action sent")
                    if cmd == "keys" and len(arg) == 1:
                        label = names.get(arg[0], label)
                    if test:
                        test.emit("Sent", name, "Playback completed. Check the effect in the target app." if cmd!="noop"
                                  else "This action intentionally blocks the input.")
                    self.notice("Applied · " + (label if len(action)==1 else "Macro"))
            except Exception as exc:
                if test:
                    # Keep OS filenames and launch arguments out of copied diagnostics.
                    reason = str(exc) if isinstance(exc,RuntimeError) else type(exc).__name__+" during playback"
                    test.emit("Failed", name, reason)
                self.status.put(("notice", str(exc)))

    def disable(self):
        if self.test:
            self.test.state = "Stopped"
            self.test = None
        self.active = False
        self.token.set()
        if self.route:
            old, self.route = self.route, None
            try:
                old.cancel(stop=True)
            except RuntimeError as exc:
                self.status.put(("notice", str(exc)))
        if self.engine:
            self.engine.cancel()
        for index in self.registered:
            unregister(None, index)
        self.registered.clear()
        if self.timer:
            kill_timer(None, self.timer)
            self.timer = None
        if self.hook:
            unhook(self.hook)
            self.hook = None
        unregister(None, 1)

    def configure(self, config, test=None, ending=None):
        # A panic pause or failed setup wins over a delayed dialog close.
        if ending is not None and self.test is not ending:
            if test:
                test.state = "Stopped"
            return
        self.disable()
        self.test = test
        self.identify_until = 0
        if config is None:
            self.status.put(("paused", "Paused. Native buttons restored."))
            return
        self.token = threading.Event()
        self.config = config
        self.engine = Engine(config, self.enqueue)
        self.context = None
        preview = test and not test.live
        if not register(None, 1, PANIC[0] | 0x4000, PANIC[1]):
            if not preview:
                raise RuntimeError("Ctrl+Alt+F8 is occupied. Free it before enabling bindings.")
            test.emit("Warning", "Pause shortcut unavailable", "Ctrl+Alt+F8 is occupied. Escape closes preview.")
        shortcuts = {} if preview else keyboard_rules(config)
        for index, (pair, action) in enumerate(shortcuts.items(), 2):
            if not register(None, index, pair[0] | 0x4000, pair[1]):
                name = next(row[1] for row in config["rules"]
                            if row[1].startswith("Key ") and shortcut(row[1][4:]) == pair)
                raise RuntimeError(name + " is already reserved. Choose another shortcut.")
            self.registered[index] = action
        if self.engine.profiles or config.get("devices") or test:
            self.hook = install(14, self.callback, get_module(None), 0)
            if not self.hook:
                raise C.WinError(C.get_last_error())
        self.active = True
        self.rebuild()
        if test:
            test.state = "Live" if test.live else "Preview"
            self.status.put(("active" if test.live else "preview", "Live test · "+test.state))
            return
        self.status.put(("active", "Listening. Ctrl + Alt + F8 pauses all bindings."))

    def check_focus(self):
        current = foreground()
        if self.context is not None and current != self.context:
            if self.test and (self.engine.down or self.engine.pending or (self.route and self.route.busy())):
                self.test.emit("Focus", "Foreground window changed", "Cleared pending taps, gestures and holds.")
            self.engine.cancel(focus=True)
            if getattr(self, "route", None):
                self.route.cancel()
        self.context = current
        return current

    def schedule(self):
        needed = self.route.busy() if self.route else self.engine.down or self.engine.pending
        if needed and not self.timer:
            self.timer = set_timer(None, 0, 15, None)
            if not self.timer:
                raise C.WinError(C.get_last_error())
        elif not needed and self.timer:
            kill_timer(None, self.timer)
            self.timer = None

    def button_event(self, b, pressed, event):
        test, route, e = self.test, self.route, self.engine
        x, y = event.pt.x, event.pt.y
        current = self.check_focus()
        process = pid(current) if pressed else 0
        preview = test and not test.live
        if preview:
            if pressed and (process != os.getpid() or not test.inside(x, y)):
                return False
            if not pressed and b not in test.down:
                return False
        t = now()
        modifiers = mods() if pressed else ""
        scoped = route.apps if route else e.profiles.keys() - {"*"}
        app = test.app if preview else executable(process) if process and (scoped or test) else "*"
        delta = C.c_short(event.data >> 16).value if b in WHEEL else 0
        if test:
            test.input(b, pressed, t, x, y, app, modifiers, delta)
        transparent = b in (route or e).transparent
        if pressed and not preview and not transparent and b not in ("Back", "Forward", "Middle"):
            external = process != os.getpid() and not keep_native(b, event.pt)
            chord = b in WHEEL and any("Chord "+b in p.rules for engine in
                                       (route.engines.values() if route else [e])
                                       for p in engine.down.values())
            if not external and not chord:
                if test:
                    test.emit("Native", b, "Editor or tray control. Test outside MouseChord or use Preview.")
                return False
        if route and transparent:
            # Raw input tracks the primary button per device.
            blocked = False
        elif route:
            blocked = route.hook(b, pressed, t, x, y, app, modifiers, delta=delta)
            if test and pressed and not blocked:
                test.emit("Unbound", b, "No device profile is listening for this control right now.")
        else:
            blocked = e.event(b, pressed, t, x, y, app, modifiers)
        self.schedule()
        return blocked and not preview

    def mouse(self, code, message, address):
        if code == 0 and self.active:
            try:
                e, test = self.engine, self.test
                if message != 0x200 or e.down or (test and test.down):
                    event = MouseEvent.from_address(address)
                    if event.flags & 1:
                        if test and message != 0x200 and test.inside(event.pt.x, event.pt.y):
                            b, pressed = decode(message, event.data)
                            if b and pressed:
                                test.emit("Ignored", b, "Synthetic input. Driver software may be converting this button.")
                    elif message == 0x200:
                        if test:
                            test.motion(event.pt.x, event.pt.y, now())
                        e.move(event.pt.x, event.pt.y)
                    else:
                        b, pressed = decode(message, event.data)
                        if b and self.button_event(b, pressed, event):
                            return 1
            except Exception as exc:
                self.active = False
                self.token.set()
                if self.test:
                    self.test.emit("Failed", "Input error", str(exc))
                self.status.put(("error", str(exc)))
                post(self.tid, 0x8002, 0, 0)
        return chain(None, code, message, address)

    def pump(self):
        msg = W.MSG()
        self.tid = kernel.GetCurrentThreadId()
        user.PeekMessageW(C.byref(msg), None, 0, 0, 0)
        try:
            from mousechord.rawinput import Listener
            self.listener = Listener(self)
        except Exception as exc:
            self.status.put(("notice", f"Using shared controls. Device discovery failed. {exc}"))
        self.ready.set()
        try:
            while not self.closing.is_set() and get_message(C.byref(msg), None, 0, 0) > 0:
                try:
                    if self.listener and msg.message == 0xff:
                        self.listener.receive(msg)
                    elif self.listener and msg.message in (0xfe, 0x8003):
                        self.listener.scan()
                    elif self.listener and msg.message == 0x8004:
                        self.listener.complete()
                    elif msg.message == 0x8001:
                        self.configure(*self.commands.get_nowait())
                    elif msg.message == 0x8002:
                        self.disable()
                    elif msg.message == 0x312:  # WM_HOTKEY
                        if msg.wParam == 1:
                            if self.test:
                                self.test.emit("Stopped", "Ctrl + Alt + F8", "Bindings will stay paused after closing.")
                            self.configure(None)
                        elif self.active and msg.wParam in self.registered:
                            self.enqueue(self.registered[msg.wParam])
                    elif msg.message == 0x113 and self.active and msg.wParam == self.timer:
                        self.check_focus()
                        if self.route:
                            self.route.tick(now())
                            if self.route.missed:
                                self.route.missed = False
                                if self.test:
                                    self.test.emit("Skipped", "Missing device report",
                                                   "No source matched within 80 ms. Try the shared profile.")
                                self.status.put(("notice", "No matching device event. Passed input through."))
                        else:
                            self.engine.tick(now())
                        self.schedule()
                except Exception as exc:
                    if self.test:
                        self.test.emit("Failed", "Input service", str(exc))
                    self.disable()
                    self.status.put(("error", str(exc)))
        finally:
            self.disable()
            if self.listener:
                self.listener.close()
            if not self.closing.is_set():
                self.status.put(("error", "Input thread stopped. Restart MouseChord."))
