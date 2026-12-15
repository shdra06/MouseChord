"""Explicit macro and shortcut capture for keyboard keys and screen clicks."""
import ctypes as C
from ctypes import wintypes as W
import tkinter as tk
from tkinter import ttk, messagebox

from mousechord import winio
from mousechord.engine import BUTTONS, MODS, SPEEDS, VK, parse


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
            if name in self.held:
                return
            self.add("down " + name, timestamp)
            if not self.full:
                self.held.append(name)
        elif name in self.held:
            self.add("up " + name, timestamp)
            if not self.full:
                self.held.remove(name)

    def click(self, button, timestamp, x=None, y=None):
        if self.full:
            return
        if x is not None and y is not None:
            self.add(f"click {button} {x} {y}", timestamp)
        else:
            self.add("click " + button, timestamp)

    def close(self):
        self.lines.extend("up " + name for name in reversed(self.held))
        self.held.clear()
        self.last = None


def _vk_names():
    # Prefer canonical names (ctrl/alt/shift/win) before left/right variants when looking up by code.
    names = {}
    for name, code in VK.items():
        names.setdefault(code, name)
    return names


def _restore_parent(parent):
    try:
        if parent and parent.winfo_exists() and parent.state() == "normal":
            parent.lift()
            parent.focus_force()
    except tk.TclError:
        pass


def capture_shortcut(parent, accept, modifiers_only=False):
    """Capture a key, modifier(s), or modifier+key combo (e.g. alt+c) cleanly."""
    w = tk.Toplevel(parent, bg="white", padx=20, pady=16)
    w.title("Press modifier keys" if modifiers_only else "Press shortcut keys")
    w.transient(parent)
    w.resizable(False, False)
    w.grab_set()
    tk.Label(w, text="Press modifier keys" if modifiers_only else "Press your shortcut keys",
             font=("Segoe UI", 14, "bold"), bg="white", fg="#13283d").pack(anchor="w")
    prompt_hint = ("Hold one or more modifiers (e.g. Ctrl + Shift), then release. Press Esc to cancel."
                   if modifiers_only else
                   "For example: Alt + C, Ctrl + Shift + K, F5, or Alt. Press Esc to cancel.")
    tk.Label(w, text=prompt_hint, bg="white", fg="#50677a").pack(anchor="w", pady=(3, 10))
    live = tk.StringVar(value="Waiting for key press…")
    tk.Label(w, textvariable=live, font=("Segoe UI", 13, "bold"),
             bg="#eef0f7", fg="#5945dc", padx=14, pady=12, width=32).pack(fill="x", pady=(0, 10))
    names = _vk_names()
    mod_map = {18: "alt", 164: "alt", 165: "alt", 17: "ctrl", 162: "ctrl", 163: "ctrl",
               16: "shift", 160: "shift", 161: "shift", 91: "win", 92: "win"}
    held_mods = set()
    seen_mods = set()
    down_keys = set()
    chosen = []
    abort = False
    releasing_until = 0
    handle = None
    timer = None

    @winio.HOOK
    def on_key(code, message, address):
        nonlocal abort, releasing_until
        if code == 0:
            event = KeyEvent.from_address(address)
            if not event.flags & 16:
                down = not bool(event.flags & 128)
                if chosen or abort:
                    if down:
                        down_keys.add(event.vk)
                    else:
                        down_keys.discard(event.vk)
                        if event.vk in mod_map:
                            held_mods.discard(mod_map[event.vk])
                    return 1
                if event.vk == 27 and down and not held_mods:
                    abort = True
                    down_keys.add(event.vk)
                    releasing_until = winio.now() + 800
                    return 1
                if event.vk in mod_map:
                    m = mod_map[event.vk]
                    if down:
                        held_mods.add(m)
                        seen_mods.add(m)
                        down_keys.add(event.vk)
                    else:
                        held_mods.discard(m)
                        down_keys.discard(event.vk)
                        if not held_mods and not down_keys and seen_mods:
                            ordered = [k for k in MODS if k in seen_mods]
                            chosen.append("+".join(ordered))
                            releasing_until = winio.now() + 400
                    return 1
                key_name = names.get(event.vk)
                if key_name:
                    if down:
                        down_keys.add(event.vk)
                        if modifiers_only:
                            if held_mods:
                                chosen.append("+".join(m for m in MODS if m in held_mods))
                                releasing_until = winio.now() + 800
                        else:
                            ordered = [m for m in MODS if m in held_mods]
                            chosen.append("+".join([*ordered, key_name]))
                            releasing_until = winio.now() + 1200
                    else:
                        down_keys.discard(event.vk)
                return 1
        return winio.chain(None, code, message, address)

    # Pin ctypes callback on the window so GC never frees the WINFUNCTYPE thunk while hooked.
    w._hook_cb = on_key

    def cleanup(event=None):
        nonlocal handle, timer
        if event is not None and event.widget != w:
            return
        if handle:
            winio.unhook(handle)
            handle = None
        w._hook_cb = None
        if timer:
            w.after_cancel(timer)
            timer = None
        try:
            w.grab_release()
        except tk.TclError:
            pass

    def finish_close(result=None):
        cleanup()
        if w.winfo_exists():
            w.destroy()
        _restore_parent(parent)
        if result is not None:
            accept(result)

    def poll():
        nonlocal timer
        if not w.winfo_exists():
            return
        ready_to_close = not down_keys and not held_mods
        timed_out = releasing_until and winio.now() >= releasing_until
        if abort and (ready_to_close or timed_out):
            finish_close(None)
            return
        if chosen and (ready_to_close or timed_out):
            finish_close(chosen[0])
            return
        if chosen:
            live.set("Captured " + chosen[0].replace("+", " + ").title() + " — release keys…")
        elif held_mods:
            live.set(" + ".join(m.title() for m in MODS if m in held_mods) + " + …")
        else:
            live.set("Waiting for key press…")
        timer = w.after(25, poll)

    handle = winio.install(13, on_key, winio.get_module(None), 0)
    if not handle:
        live.set("Could not capture keys. Type the combo manually.")
    tk.Button(w, text="Cancel", command=lambda: finish_close(None), relief="flat", bd=0,
              bg="#e8e8fa", fg="#443aa7", padx=12, pady=6, cursor="hand2").pack()
    w.protocol("WM_DELETE_WINDOW", lambda: finish_close(None))
    w.bind("<Destroy>", cleanup)
    w.lift()
    w.focus_force()
    poll()
    return w


def record(root, accept):
    w = tk.Toplevel(root, bg="white", padx=20, pady=18)
    w.title("Record a macro")
    w.transient(root)
    w.resizable(False, False)
    try:
        w.attributes("-topmost", True)
    except tk.TclError:
        pass
    source = tk.StringVar(value="Keyboard + screen clicks")
    speed = tk.StringVar(value="Instant")
    track_pos = tk.BooleanVar(value=True)
    status = tk.StringVar(value="Click Start recording, press keys or click on screen, then click Stop.")
    preview = tk.StringVar(value="0 actions recorded")
    tk.Label(w, text="Record a macro", font=("Segoe UI", 16, "bold"),
             bg="white", fg="#13283d").pack(anchor="w")
    tk.Label(w, text="Records only keyboard keys and screen clicks (ignores Start/Stop). Esc stops recording.",
             bg="white", fg="#50677a").pack(anchor="w", pady=(3, 10))
    row = tk.Frame(w, bg="white")
    row.pack(fill="x")
    mode = ttk.Combobox(row, textvariable=source, width=23, state="readonly",
                        values=("Keyboard + screen clicks", "Keyboard only", "Screen clicks only"))
    mode.pack(side="left")
    ttk.Combobox(row, textvariable=speed, width=14, state="readonly",
                 values=tuple(SPEEDS)).pack(side="right")
    ttk.Label(row, text="Playback  ", background="white").pack(side="right")
    opt = tk.Frame(w, bg="white")
    opt.pack(fill="x", pady=(6, 4))
    pos_check = tk.Checkbutton(opt, text="Remember click screen coordinates", variable=track_pos,
                               bg="white", activebackground="white", fg="#13283d")
    pos_check.pack(side="left")
    banner = tk.Label(w, text="Ready — click Start recording", bg="#13283d", fg="white",
                      font=("Segoe UI", 12, "bold"), pady=10)
    banner.pack(fill="x", pady=(4, 8))
    log_frame = tk.Frame(w, bg="#f4f5fb")
    log_frame.pack(fill="both", expand=True)
    log_box = tk.Text(log_frame, width=56, height=9, font=("Consolas", 10), bg="#f4f5fb",
                      fg="#13283d", relief="flat", padx=10, pady=8, state="disabled")
    log_scroll = ttk.Scrollbar(log_frame, command=log_box.yview)
    log_box.configure(yscrollcommand=log_scroll.set)
    log_scroll.pack(side="right", fill="y")
    log_box.pack(side="left", fill="both", expand=True)
    tk.Label(w, textvariable=status, bg="white", fg="#50677a", wraplength=480, justify="left").pack(anchor="w", pady=(8, 2))
    tk.Label(w, textvariable=preview, bg="white", fg="#007565", font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(0, 8))

    data = Capture()
    key_hook = None
    mouse_hook = None
    active = False
    arm_after_id = None
    names = _vk_names()
    abort = False
    latest = ""
    deadline = 0
    rendered_count = -1
    rec_bounds = (0, 0, 0, 0)
    w_hwnd = 0
    try:
        root_hwnd = root.winfo_id()
    except tk.TclError:
        root_hwnd = 0
    block_keys = False
    keep_pos = True

    def update_bounds(event=None):
        nonlocal rec_bounds, w_hwnd
        if w.winfo_exists():
            x0, y0 = w.winfo_rootx(), w.winfo_rooty()
            rec_bounds = (x0, y0, x0 + w.winfo_width(), y0 + w.winfo_height())
            w_hwnd = w.winfo_id()

    def inside_recorder(pt):
        x0, y0, x1, y1 = rec_bounds
        if x0 <= pt.x < x1 and y0 <= pt.y < y1:
            return True
        if w_hwnd:
            target = winio.at_point(pt)
            if target and (target == w_hwnd or winio.ancestor(target, 2) == w_hwnd):
                return True
        return False

    def render_steps():
        nonlocal rendered_count
        if len(data.lines) == rendered_count:
            return
        rendered_count = len(data.lines)
        log_box.configure(state="normal")
        log_box.delete("1.0", "end")
        if data.lines:
            log_box.insert("1.0", "\n".join(data.lines))
            log_box.see("end")
        else:
            log_box.insert("1.0", "Keyboard actions and screen clicks will appear here…")
        log_box.configure(state="disabled")

    def unhook_all():
        nonlocal key_hook, mouse_hook, arm_after_id
        if arm_after_id:
            w.after_cancel(arm_after_id)
            arm_after_id = None
        if key_hook:
            winio.unhook(key_hook)
            key_hook = None
        if mouse_hook:
            winio.unhook(mouse_hook)
            mouse_hook = None

    def stop():
        nonlocal active
        was_active = active
        active = False
        unhook_all()
        data.close()
        mode.configure(state="readonly")
        pos_check.configure(state="normal")
        start_btn.configure(state="normal", text="Record again" if data.lines else "Start recording")
        stop_btn.configure(state="disabled")
        clear_btn.configure(state="normal" if data.lines else "disabled")
        use_btn.configure(state="normal" if data.lines else "disabled")
        banner.configure(bg="#13283d", text="Stopped" if was_active or data.lines else "Ready — click Start recording")
        render_steps()
        count = sum(1 for ln in data.lines if not ln.startswith("wait "))
        if data.lines:
            status.set("Stopped. Review your keyboard keys and clicks above, then click Use recording.")
        else:
            status.set("Click Start recording, press keys or click on screen, then click Stop.")
        preview.set(f"{count} actions ({len(data.lines)} steps including delays)")

    @winio.HOOK
    def capture_key(code, message, address):
        nonlocal abort, latest
        if code == 0 and active:
            if not abort and winio.now() < deadline:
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
                        latest = f"Unsupported key (vk={event.vk})"
                    if block_keys:
                        return 1
                    win_held = bool((winio.key_state(91) & 0x8000) or (winio.key_state(92) & 0x8000))
                    if not win_held and event.vk != 44 and winio.foreground() == w_hwnd:
                        return 1
            elif abort:
                return 1
        return winio.chain(None, code, message, address)

    @winio.HOOK
    def capture_mouse(code, message, address):
        nonlocal latest
        if code == 0 and active and message != 0x200:
            if winio.now() < deadline:
                event = winio.MouseEvent.from_address(address)
                if not (event.flags & 1) and not inside_recorder(event.pt):
                    btn, pressed = winio.decode(message, event.data)
                    if btn in BUTTONS and pressed:
                        if keep_pos:
                            data.click(btn, winio.now(), event.pt.x, event.pt.y)
                            latest = f"click {btn} ({event.pt.x}, {event.pt.y})"
                        else:
                            data.click(btn, winio.now())
                            latest = f"click {btn}"
        return winio.chain(None, code, message, address)

    w._hook_cbs = (capture_key, capture_mouse)
    timer = None

    def cleanup(event):
        nonlocal timer, active
        if event.widget != w:
            return
        active = False
        unhook_all()
        w._hook_cbs = ()
        if timer:
            w.after_cancel(timer)
            timer = None

    def monitor():
        nonlocal timer
        if not w.winfo_exists():
            return
        if active:
            if abort or data.full or winio.now() >= deadline:
                stop()
            else:
                render_steps()
                actions = sum(1 for ln in data.lines if not ln.startswith("wait "))
                preview.set(f"{actions} actions   •   {latest}" if latest else f"{actions} actions")
                if data.lines:
                    use_btn.configure(state="normal")
        timer = w.after(40, monitor)

    def start():
        nonlocal active, abort, latest, deadline, data, rendered_count, arm_after_id, block_keys, keep_pos
        if active:
            return
        if winio.mods():
            status.set("Release Ctrl, Shift, Alt and Win before starting.")
            return
        update_bounds()
        data = Capture()
        rendered_count = -1
        render_steps()
        abort, latest = False, ""
        deadline = winio.now() + 60000
        selected_mode = source.get()
        want_keys = selected_mode != "Screen clicks only"
        want_mouse = selected_mode != "Keyboard only"
        block_keys = selected_mode == "Keyboard only"
        keep_pos = bool(track_pos.get())
        mode.configure(state="disabled")
        pos_check.configure(state="disabled")
        start_btn.configure(state="disabled")
        stop_btn.configure(state="normal")
        clear_btn.configure(state="disabled")
        use_btn.configure(state="disabled")
        banner.configure(bg="#93384b", text="●  Recording keyboard keys & screen clicks — press Esc or Stop")
        status.set("Start/Stop clicks are ignored. Press Esc or click Stop when done.")

        def arm():
            nonlocal active, key_hook, mouse_hook, arm_after_id
            arm_after_id = None
            if not w.winfo_exists():
                return
            update_bounds()
            if want_keys:
                key_hook = winio.install(13, capture_key, winio.get_module(None), 0)
                if not key_hook:
                    stop()
                    status.set("Could not start keyboard capture.")
                    return
            if want_mouse:
                mouse_hook = winio.install(14, capture_mouse, winio.get_module(None), 0)
                if not mouse_hook:
                    stop()
                    status.set("Could not start screen click capture.")
                    return
            active = True

        # Wait briefly so the Start button release finishes before global click capture arms.
        arm_after_id = w.after(140, arm)

    def clear():
        nonlocal rendered_count, latest
        if active:
            return
        data.lines.clear()
        data.held.clear()
        data.last = None
        data.full = False
        latest = ""
        rendered_count = -1
        render_steps()
        preview.set("0 actions recorded")
        clear_btn.configure(state="disabled")
        use_btn.configure(state="disabled")

    def finish():
        stop()
        if data.lines:
            value = "speed " + speed.get() + "\n" + "\n".join(data.lines)
            try:
                parse(value)
            except ValueError as exc:
                messagebox.showerror("Check recording", str(exc), parent=w)
                return
            w.destroy()
            _restore_parent(root)
            accept(value)

    def close():
        stop()
        w.destroy()
        _restore_parent(root)

    w.bind("<Configure>", update_bounds)
    w.bind("<Escape>", lambda e: stop())
    w.bind("<Destroy>", cleanup)
    w.protocol("WM_DELETE_WINDOW", close)
    controls = tk.Frame(w, bg="white")
    controls.pack(pady=(4, 0), fill="x")
    start_btn = tk.Button(controls, text="Start recording", command=start, relief="flat", bd=0,
                          bg="#5945dc", fg="white", font=("Segoe UI", 10, "bold"),
                          padx=12, pady=6, cursor="hand2")
    start_btn.pack(side="left", padx=(0, 6))
    stop_btn = tk.Button(controls, text="Stop", command=stop, relief="flat", bd=0,
                         bg="#e8e8fa", fg="#443aa7", font=("Segoe UI", 10, "bold"),
                         padx=12, pady=6, cursor="hand2", state="disabled")
    stop_btn.pack(side="left", padx=(0, 6))
    clear_btn = ttk.Button(controls, text="Clear", command=clear, state="disabled")
    clear_btn.pack(side="left")
    use_btn = ttk.Button(controls, text="Use recording", command=finish, state="disabled")
    use_btn.pack(side="right", padx=(6, 0))
    ttk.Button(controls, text="Cancel", command=close).pack(side="right")
    w.update_idletasks()
    update_bounds()
    render_steps()
    monitor()
    return w
