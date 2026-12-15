"""Explicit, focus-scoped macro capture. No background keyboard listener."""
import ctypes as C
import os
from ctypes import wintypes as W
import tkinter as tk
from tkinter import ttk, messagebox

from mousechord import winio
from mousechord.engine import SPEEDS, VK, parse


class KeyEvent(C.Structure):
    _fields_ = [("vk", W.DWORD), ("scan", W.DWORD), ("flags", W.DWORD),
                ("time", W.DWORD), ("extra", C.c_size_t)]


class Capture:
    def __init__(self):
        self.lines = []
        self.last = None
        self.held = []
        self.full = False

    def add(self, line, timestamp):
        if len(self.lines) + len(self.held) >= 196:
            self.full = True
            return
        if self.last is not None:
            delay = min(10000, max(0, timestamp-self.last))
            if delay:
                self.lines.append("wait " + str(delay))
        self.last = timestamp
        self.lines.append(line)

    def key(self, name, down, timestamp):
        if self.full:
            return
        if down:
            self.add("down " + name, timestamp)
            if not self.full and name not in self.held:
                self.held.append(name)
        elif name in self.held:
            self.add("up " + name, timestamp)
            if not self.full:
                self.held.remove(name)

    def close(self):
        self.lines.extend("up " + name for name in reversed(self.held))
        self.held.clear()
        self.last = None


def record(root, accept):
    w = tk.Toplevel(root, bg="white", padx=20, pady=18)
    w.title("Record a macro")
    w.transient(root)
    w.resizable(False, False)
    w.grab_set()
    source = tk.StringVar(value="Keyboard only")
    speed = tk.StringVar(value="Instant")
    status = tk.StringVar(value="Click the pad, perform your shortcut, then click Stop.")
    preview = tk.StringVar(value="No events yet")
    tk.Label(w, text="Record a macro", font=("Segoe UI", 16, "bold"),
             bg="white", fg="#13283d").pack(anchor="w")
    tk.Label(w, text="Keys stay in this pad. Never record passwords. Esc stops capture.",
             bg="white", fg="#50677a").pack(anchor="w", pady=(3, 12))
    row = tk.Frame(w, bg="white")
    row.pack(fill="x")
    mode = ttk.Combobox(row, textvariable=source, width=20, state="readonly",
                        values=("Keyboard only", "Mouse only", "Keyboard + mouse"))
    mode.pack(side="left")
    ttk.Combobox(row, textvariable=speed, width=15, state="readonly",
                 values=tuple(SPEEDS)).pack(side="right")
    ttk.Label(row, text="Playback  ", background="white").pack(side="right")
    pad = tk.Canvas(w, width=482, height=135, bg="#13283d", highlightthickness=0)
    pad.pack(pady=12)
    caption = pad.create_text(241, 67, text="Click to start", fill="white",
                              font=("Segoe UI", 14, "bold"))
    tk.Label(w, textvariable=status, bg="white", fg="#50677a").pack()
    tk.Label(w, textvariable=preview, bg="white", fg="#007565").pack(pady=5)
    data = Capture()
    handle = None
    active = False
    owner = None
    names = {code: name for name, code in VK.items()}
    abort = False
    latest = ""
    deadline = 0

    def stop():
        nonlocal active, handle
        active = False
        if handle:
            winio.unhook(handle)
            handle = None
        data.close()
        mode.configure(state="readonly")
        pad.configure(bg="#13283d")
        pad.itemconfigure(caption, text="Click to record again" if data.lines else "Click to start")
        status.set("Stopped. Use recording to review the steps in your binding.")
        preview.set(f"{len(data.lines)} steps including pauses")

    @winio.HOOK
    def capture(code, message, address):
        nonlocal abort, latest
        if code == 0 and active:
            if winio.foreground() != owner:
                abort = True
            elif not abort and winio.now() < deadline:
                event = KeyEvent.from_address(address)
                if not event.flags & 16:
                    if event.vk == 27:
                        abort = True
                        return 1
                    name = names.get(event.vk)
                    if name:
                        down = not bool(event.flags & 128)
                        data.key(name, down, winio.now())
                        latest = ("↓ " if down else "↑ ") + name
                    else:
                        latest = "Unsupported key skipped"
                    return 1
        return winio.chain(None, code, message, address)

    timer = None

    def cleanup(event):
        nonlocal handle, timer, active
        if event.widget != w:
            return
        active = False
        if handle:
            winio.unhook(handle)
            handle = None
        if timer:
            w.after_cancel(timer)
            timer = None

    def monitor():
        nonlocal timer
        if not w.winfo_exists():
            return
        if active:
            if (abort or data.full or winio.foreground() != owner or
                    w.focus_get() != pad or winio.now() >= deadline):
                stop()
            else:
                preview.set(f"{len(data.lines)} steps   •   {latest}")
        timer = w.after(50, monitor)

    def start():
        nonlocal active, handle, owner, abort, latest, deadline, data
        if winio.mods():
            status.set("Release Ctrl, Shift, Alt and Win before starting.")
            return
        pad.focus_set()
        owner = winio.foreground()
        if winio.pid(owner) != os.getpid():
            return
        data = Capture()
        abort, latest = False, ""
        deadline = winio.now()+60000
        if source.get() != "Mouse only":
            handle = winio.install(13, capture, winio.get_module(None), 0)
            if not handle:
                status.set("Could not start keyboard capture.")
                return
        active = True
        mode.configure(state="disabled")
        pad.configure(bg="#93384b")
        pad.itemconfigure(caption, text="●  Recording inside this pad")
        status.set("Stops on focus loss, Esc, 60 seconds or the step limit.")

    def mouse(event):
        nonlocal latest
        if not active:
            if event.num == 1:
                start()
        elif source.get() != "Keyboard only":
            name = {1: "Left", 2: "Middle", 3: "Right"}.get(event.num)
            if event.delta:
                name = "WheelUp" if event.delta > 0 else "WheelDown"
            if name:
                data.add("click " + name, winio.now())
                latest = name
        return "break"

    def finish():
        stop()
        if data.lines:
            value = "speed " + speed.get() + "\n" + "\n".join(data.lines)
            try:
                parse(value)
            except ValueError as exc:
                messagebox.showerror("Check recording", str(exc), parent=w)
                return
            accept(value)
            w.destroy()

    def close():
        stop()
        w.destroy()

    pad.bind("<ButtonPress>", mouse)
    pad.bind("<MouseWheel>", mouse)
    pad.bind("<FocusOut>", lambda e: stop() if active else None)
    w.bind("<Escape>", lambda e: stop())
    w.bind("<Destroy>", cleanup)
    w.protocol("WM_DELETE_WINDOW", close)
    controls = tk.Frame(w, bg="white")
    controls.pack(pady=6)
    for title, callback in (("Cancel", close), ("Stop", stop), ("Use recording", finish)):
        ttk.Button(controls, text=title, command=callback).pack(side="left", padx=4)
    monitor()
    return w
