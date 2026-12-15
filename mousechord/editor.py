"""MouseChord for Windows. Run with python -m mousechord."""
import copy
import json
import os
from pathlib import Path
import queue
import re
import sys
import tempfile
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

from mousechord.engine import (BUTTONS, DEFAULT, MODES, MODS, SPEEDS, WHEEL,
                    compile_rules, extend_path, parse, unpack)
from mousechord import winio
from mousechord.devices import mouse_only
from mousechord.bindings import title, matches, conflicts, merge, keywords, combo_plan, preview as preset_preview
from mousechord.interface import enable_dpi, scale_for, apply_style
from mousechord import desktop, __version__
from mousechord.device import DeviceMap, MINT, PANEL, pill
from mousechord.recorder import record
from mousechord.templates import ACTIONS as PRESETS, GROUPS, LAYOUTS

HOME = Path(os.environ["LOCALAPPDATA"]) / "MouseChord"
CONFIG = HOME / "bindings.json"
INK, MUTED, TEAL, BG = "#1d2237", "#5b637c", "#5945dc", "#eef0f7"
KINDS = ("Mouse", "Keyboard", "Mixed")
HINTS = {
    "Tap": "Runs on release. Extra clicks add a short wait.",
    "Instant": "Runs on press. Use as the only rule for this input.",
    "Double": "Two clicks inside your click window.",
    "Triple": "Three clicks inside your click window.",
    "Hold": "Fires once at the hold threshold.",
    "Repeat": "Repeats while held. Use short actions.",
    "Gesture": "Hold, move, release. U R D L = up, right, down, left.",
    "Chord": "Hold the first button, then press the second.",
}


def validate(config):
    if not isinstance(config, dict) or not isinstance(config.get("rules"), list):
        raise ValueError("Expected a MouseChord profile")
    if len(config["rules"]) > 500:
        raise ValueError("Too many bindings")
    for key in ("gap", "hold", "step", "rate"):
        if type(config.get(key)) is not int:
            raise ValueError("Invalid timing")
    for row in config["rules"]:
        if not isinstance(row, list) or len(row) != 4 or not all(isinstance(v, str) for v in row):
            raise ValueError("Invalid binding")
    compile_rules(config)
    profiles = config.get("devices", {})
    if not isinstance(profiles, dict):
        raise ValueError("Expected a list of mouse profiles keyed by device ID.")
    global_keys = [r for r in config["rules"] if r[1].startswith("Key ")]
    for key, child in profiles.items():
        if (not re.fullmatch("[a-f0-9]{24}", key) or not isinstance(child, dict)
                or "devices" in child):
            raise ValueError("Invalid mouse profile or device ID.")
        validate(child)
        if any(r[1].startswith("Key ") for r in child["rules"]):
            raise ValueError("Keyboard shortcuts belong in All mice.")
        if global_keys:
            compile_rules(dict(child, rules=child["rules"] + global_keys))
    return config


def read_config(path):
    if path.stat().st_size > 2_000_000:
        raise ValueError("Profile exceeds 2 MB")
    return validate(json.loads(path.read_text(encoding="utf-8")))


def write_config(path, data):
    text = json.dumps(validate(data), indent=2, ensure_ascii=False)
    if len(text.encode("utf-8")) > 2_000_000:
        raise ValueError("Profile exceeds 2 MB")
    path.parent.mkdir(exist_ok=True, parents=True)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         prefix=".mousechord-", delete=False) as file:
            tmp = Path(file.name)
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
        tmp.replace(path)
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)


def label(parent, text, size=10, color=INK, bold=False, **kwargs):
    return tk.Label(parent, text=text, font=("Segoe UI", size, "bold" if bold else "normal"),
                    bg=parent["bg"], fg=color, **kwargs)


def box(parent, bg="white", **kwargs):
    return tk.Frame(parent, bg=bg, **kwargs)


def button(parent, text, command, accent=False, flat=False):
    return tk.Button(parent, text=text, command=command, relief="flat", bd=0,
                     font=("Segoe UI", -13, "bold"), padx=11, pady=6, cursor="hand2",
                     bg=TEAL if accent else parent["bg"] if flat else "#e8e8fa",
                     fg="white" if accent else MUTED if flat else "#443aa7",
                     activebackground="#d9d6ff", activeforeground=INK)


def dialog(root, title):
    w = tk.Toplevel(root, bg="white", padx=22, pady=18)
    w.title(title)
    w.transient(root)
    w.resizable(False, False)
    w.grab_set()
    return w


class Editor:
    def __init__(self, root, check=False, hidden=False):
        self.root, self.index, self.active = root, None, False
        self.check = check
        self.config = copy.deepcopy(DEFAULT)
        self.service = self.tray = self.poll_id = None
        self.startup = tk.BooleanVar(value=False)
        self.closed = False
        self.tester = None
        self.message = tk.StringVar(value="Starting…")
        root.title(f"MouseChord  •  {__version__}")
        root.configure(bg=BG)
        root.option_add("*Font", "{Segoe UI} -13")
        self.scale = z = scale_for(root)
        width = min(round(1170*z), max(round(960*z), root.winfo_screenwidth()-48))
        height = min(round(810*z), max(round(632*z), root.winfo_screenheight()-90))
        root.geometry(f"{width}x{height}")
        root.minsize(round(960*z), round(632*z))
        root.protocol("WM_DELETE_WINDOW", self.hide)
        error = None
        if not check and CONFIG.exists():
            try:
                self.config = read_config(CONFIG)
            except Exception as exc:
                error = f"Could not load bindings. Defaults are paused. {exc}"
        self.profiles = self.config.pop("devices", {})
        self.shared = self.config
        self.scope = ""
        self.connected, self.seen = {}, {}
        self.controls = BUTTONS + WHEEL
        self.header()
        self.body()
        apply_style(self)
        self.device_list([])
        self.refresh()
        self.load(0 if self.config["rules"] else None)
        if not check:
            try:
                entry = desktop.startup_entry()
                self.startup.set(entry == desktop.startup_command())
                if entry and not self.startup.get():
                    self.start_switch.configure(text="Update startup path")
            except OSError:
                self.start_switch.configure(state="disabled")
            try:
                self.tray = desktop.Tray()
            except OSError:
                self.tray = None
            self.service = winio.Runtime()
            self.poll()
            if error:
                self.message.set(error)
            else:
                self.apply()
            if hidden and (error or not self.tray or not self.tray.visible):
                self.show()

    def header(self):
        top = box(self.root, "white", padx=22, pady=12)
        top.pack(fill="x")
        logo = tk.Canvas(top, width=36, height=36, bg="white", highlightthickness=0)
        logo.pack(side="left")
        pill(logo, 0, 0, 36, 36, 10, fill=TEAL)
        logo.create_line(9, 25, 9, 11, 18, 20, 27, 11, 27, 25, width=3,
                         fill="white", joinstyle="round", capstyle="round")
        self.root.iconphoto(True, self.make_icon())
        label(top, "MouseChord", -21, bold=True).pack(side="left", padx=(10, 22))
        for name, fn in (("Layouts", self.layouts), ("Timing", self.timing),
                         ("Import", self.import_file), ("Export", self.export), ("Help", self.help)):
            button(top, name, fn, flat=True).pack(side="left", padx=1)
        button(top, "Live test", self.live_test).pack(side="left",padx=6)
        self.toggle = button(top, "Enable", self.pause, True)
        self.toggle.pack(side="right")
        self.badge = label(top, "●   PAUSED", -12, MUTED, True)
        self.badge.pack(side="right", padx=16)
        foot = box(self.root, BG, padx=22, pady=10)
        foot.pack(side="bottom", fill="x")
        button(foot, "Quit", self.exit).pack(side="right")
        button(foot, "Hide to tray", self.hide).pack(side="right", padx=(6, 8))
        self.start_switch = tk.Checkbutton(foot, text="Start with Windows", bg=BG, activebackground=BG,
                                           variable=self.startup, fg=INK, font=("Segoe UI",-13),
                                           cursor="hand2", command=self.change_startup)
        self.start_switch.pack(side="right", padx=(0, 14))
        label(foot, "", -13, textvariable=self.message, color=MUTED, anchor="w").pack(
            fill="x", expand=True, side="left")

    @staticmethod
    def make_icon():
        photo = tk.PhotoImage(width=32, height=32)
        for y in range(32):
            for x in range(32):
                if (x-15.5)**2 + (y-15.5)**2 <= 237:
                    white = ((x-15.5)**2 + (y-min(19,max(12,y)))**2 <= 49 and
                             y not in (14,15) and (y > 15 or x not in (15,16)))
                    photo.put("white" if white else TEAL, (x,y))
        return photo

    def body(self):
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("Treeview", rowheight=33, font=("Segoe UI", -13), foreground=INK,
                        borderwidth=0, background="white", fieldbackground="white")
        style.map("Treeview", background=[("selected", "#ebe9ff")], foreground=[("selected", "#4334b0")])
        style.configure("Treeview.Heading", background="#f5f6fb", foreground=MUTED,
                        font=("Segoe UI", -11, "bold"), relief="flat", padding=6)
        style.configure("Vertical.TScrollbar", troughcolor="#f7f8fc", borderwidth=0,
                        background="#d0d5e2", arrowsize=11, arrowcolor=MUTED)
        for field in ("TCombobox", "TEntry"):
            style.configure(field, padding=6, foreground=INK, fieldbackground="#fafbfe",
                            bordercolor="#dbdfea", lightcolor="#fafbfe", darkcolor="#fafbfe",
                            arrowsize=12, arrowcolor=MUTED)
            style.map(field, fieldbackground=[("readonly", "#fafbfe"), ("disabled", BG)],
                      bordercolor=[("focus", TEAL)], foreground=[("readonly", INK)])
        area = box(self.root, BG, padx=20, pady=0)
        area.pack(fill="both", expand=True, pady=(16,0))
        right = box(area, padx=21, pady=16, width=404)
        right.pack(side="right", fill="y", padx=(16, 0))
        right.pack_propagate(False)
        left = box(area, BG)
        left.pack(side="left", fill="both", expand=True)
        left.columnconfigure(0, weight=1)
        left.rowconfigure(0, weight=3, minsize=335)
        left.rowconfigure(1, weight=2, minsize=168)
        hero = box(left, PANEL)
        hero.grid(row=0, column=0, sticky="nsew")
        row = box(hero, PANEL, padx=18, pady=10)
        row.pack(fill="x")
        self.devices = ttk.Combobox(row, state="readonly", width=18)
        self.devices.pack(side="left", fill="x", expand=True, padx=(0,8))
        self.devices.bind("<<ComboboxSelected>>", lambda e: self.switch_scope(self.keys[self.devices.current()]))
        button(row, "Identify", self.identify).pack(side="left")
        self.reset_button = button(row, "Use shared", self.inherit)
        self.reset_button.pack(side="left", padx=(6,0))
        self.device = DeviceMap(hero, self.choose_button)
        self.device.pack(fill="both", expand=True)
        listing = box(left, padx=12, pady=10)
        listing.grid(row=1, column=0, sticky="nsew", pady=(14, 0))
        row = box(listing)
        row.pack(fill="x", pady=(0, 9))
        self.count = label(row, "Bindings", -14, bold=True)
        self.count.pack(side="left")
        button(row, "+ New", self.new, True).pack(side="right")
        button(row, "Copy", self.duplicate).pack(side="right", padx=5)
        button(row, "Delete", self.delete, flat=True).pack(side="right")
        self.filter = tk.StringVar()
        label(row, "Find", -13, MUTED).pack(side="left", padx=(9,4))
        search = ttk.Entry(row, width=7, textvariable=self.filter)
        search.pack(side="left", fill="x", expand=True, padx=(0,4))
        search.bind("<Escape>", lambda e: self.filter.set(""))
        self.root.bind("<Control-f>", lambda e: search.focus_set())
        self.root.bind("<Control-k>", lambda e: self.templates() if not self.root.grab_current() else None)
        grid = box(listing)
        grid.pack(fill="both", expand=True)
        self.table = ttk.Treeview(grid, columns=("Input", "Trigger", "Action", "App"),
                                  show="headings", selectmode="browse", height=1)
        for name, width in zip(self.table["columns"], (108, 125, 190, 72)):
            self.table.column(name, width=width, minwidth=48, anchor="w")
            self.table.heading(name, text=name.upper(), anchor="w")
        scroll = ttk.Scrollbar(grid, command=self.table.yview)
        scroll.pack(side="right", fill="y")
        self.table.configure(yscrollcommand=scroll.set)
        self.table.pack(fill="both", expand=True)
        self.table.bind("<<TreeviewSelect>>", self.selected)
        self.filter.trace_add("write", self.filter_rows)
        headline = box(right)
        headline.pack(fill="x",pady=(0,6))
        self.title = label(headline, "Edit binding", -20, bold=True)
        self.title.pack(side="left")
        button(headline,"+ Create combo",self.combos).pack(side="right")
        self.fields = {}
        self.rows = {}
        self.tabs = {}
        segment = box(right, BG, padx=3, pady=3)
        segment.pack(fill="x", pady=(0,10))
        self.fields["Source"] = (tk.StringVar(), segment, None)
        for name in KINDS:
            tab = button(segment, name, lambda n=name: self.source(n))
            tab.pack(side="left", expand=True, fill="x")
            self.tabs[name] = tab
        inputs = box(right)
        inputs.pack(fill="x")
        inputs.columnconfigure(0, weight=1)
        inputs.columnconfigure(1, weight=0)
        self.action_tabs = {}
        self.kind = "Preset"
        action_bar = box(inputs,BG,padx=3,pady=3)
        action_bar.grid(row=5,column=0,columnspan=2,sticky="ew",pady=(5,3))
        for key, text in (("Preset","Preset"),("Custom","Custom action"),("Recording","Record macro")):
            fn = self.recorder if key=="Recording" else lambda k=key:self.action_kind(k)
            control = button(action_bar,text,fn)
            control.configure(padx=4,pady=4)
            control.pack(side="left",fill="x",expand=True)
            self.action_tabs[key] = control
        for j,(name, options) in enumerate((("Button", BUTTONS+WHEEL), ("Shortcut", None),
                                            ("Trigger", MODES), ("Detail", ()), ("App", None),
                                            ("Preset", tuple(PRESETS)), ("Playback", tuple("Keep delays" if k=="Recorded" else k for k in SPEEDS)))):
            row = box(inputs)
            self.rows[name] = row
            if name == "Detail":
                row.grid(row=2, column=1, padx=(6,0), sticky="ew", pady=3)
            else:
                row.grid(row=j+int(j>=5), column=0, columnspan=2, sticky="ew", pady=3)
            caption = label(row, {"Preset":"Action", "Playback":"Timing"}.get(name,name), -13, color=MUTED, anchor="w", width=5 if name == "Detail" else 10)
            caption.pack(side="left")
            var = tk.StringVar()
            if options is None:
                widget = ttk.Entry(row, textvariable=var, width=16)
            else:
                widget = ttk.Combobox(row, values=options, textvariable=var, state="readonly", width=10 if name == "Detail" else 16)
            widget.pack(side="left", fill="x", expand=True)
            self.fields[name] = (var, widget, caption)
            if name in ("Button", "Trigger", "Detail"):
                widget.bind("<<ComboboxSelected>>", self.adapt)
            if name == "Preset":
                widget.bind("<<ComboboxSelected>>", lambda e: self.script(PRESETS[self.val("Preset")]))
                widget.bind("<KeyPress>", self.type_preset)
        self.hint = label(right, "", -12, color=MUTED, anchor="w", justify="left", wraplength=356)
        self.hint.pack(fill="x", pady=6)
        row = box(right)
        row.pack(fill="x", pady=(0, 8))
        self.step_title = label(row,"PRESET PREVIEW",-11,MUTED,True)
        self.step_title.pack(side="left")
        self.action_tool = button(row,"Search presets",self.templates)
        self.action_tool.pack(side="right")
        self.draw_button = button(row,"Draw path",self.draw_gesture)
        self.draw_button.configure(padx=6)
        self.save_button = button(right, "Save & enable", self.save, True)
        self.save_button.pack(side="bottom", fill="x", pady=(10, 0))
        self.steps = tk.Text(right, width=1, height=1, font=("Consolas", -14), bg="#f4f5fb",
                             fg=INK, relief="flat", padx=10, pady=8, undo=True, wrap="char")
        self.steps.pack(fill="both", expand=True)
        self.steps.bind("<<Modified>>", self.edited)
        for var, _, _ in self.fields.values():
            var.trace_add("write", self.preview_clash)
        self.compact = None
        self.root.bind("<Configure>", self.resize)

    def resize(self, event):
        if event.widget != self.root:
            return
        compact = event.height < 710*self.scale
        if compact != self.compact:
            self.compact = compact
            for component in ("TCombobox", "TEntry"):
                ttk.Style(self.root).configure(component, padding=3 if compact else 6)
            for name, row in self.rows.items():
                # Give the macro field a full line even with every optional field open.
                if row.winfo_manager() == "grid":
                    row.grid_configure(pady=1 if compact else 3)
            self.hint.pack_configure(pady=1 if compact else 6)
            if hasattr(self, "tip"):
                self.hint.configure(height=1 if compact else 2,
                                    text=self.tip.splitlines()[0] if compact else self.tip)
            self.preview_clash()
            self.steps.configure(pady=3 if compact else 8)
            self.steps.master.configure(pady=7 if compact else 16)

    def edited(self, event):
        if self.steps.edit_modified():
            self.steps.edit_modified(False)
            if self.kind != "Custom":
                return
            value = self.steps.get("1.0", "end-1c").strip()
            self.set("Preset", next((k for k,v in PRESETS.items() if v == value), "Custom"))

    def source(self, name):
        if name != self.val("Source"):
            self.set("Source", name)
            self.set("Shortcut", {"Keyboard": "ctrl+shift+j", "Mixed": "ctrl"}.get(name, ""))
            self.adapt()

    def draft(self):
        return (self.kind,tuple(self.val(k) for k in self.fields if k != "Preset" or self.kind == "Preset"),
                self.steps.get("1.0", "end-1c"))

    def may_leave(self):
        if self.draft() == self.original:
            return True
        return messagebox.askyesno("Unsaved changes", "Discard changes to this binding?",
                                   default="no", parent=self.root)

    def choose_button(self, name):
        if not self.may_leave():
            return
        rules = self.config["rules"]
        matches = [i for i, row in enumerate(rules) if not row[1].startswith("Key ")
                   and row[1].split("+")[-1] == name]
        if matches:
            matches.sort(key=lambda i: (rules[i][1] != name, rules[i][0] != "*",
                                        rules[i][2] not in ("Instant", "Tap")))
            self.load(matches[0])
        else:
            self.load(None)
            self.set("Button", name)
            self.script("switch" if name.startswith("Button") else "click " + name)
            self.adapt()
            self.original = self.draft()

    def new(self):
        if not self.may_leave():
            return
        key = self.val("Button")
        self.load(None)
        self.set("Button", key)
        used = [r[2] for r in self.config["rules"] if r[:2] == ["*", key]]
        if key not in WHEEL:
            self.set("Trigger", next((t for t in MODES[:4] if t not in used), "Gesture"))
            self.set("Detail", "U" if self.val("Trigger") == "Gesture" else "")
        self.adapt()
        self.original = self.draft()

    def val(self, name):
        value = self.fields[name][0].get().strip()
        return "Recorded" if name == "Playback" and value == "Keep delays" else value

    def set(self, name, value):
        if name == "Playback" and value == "Recorded":
            value = "Keep delays"
        self.fields[name][0].set(value)

    def adapt(self, event=None):
        source = self.val("Source")
        kb = source == "Keyboard"
        mixed = source == "Mixed"
        if event and event.widget == self.fields["Source"][1]:
            self.set("Shortcut", "ctrl+shift+j" if kb else "ctrl" if mixed else "")
        if kb:
            self.set("Trigger", "Tap")
            self.set("App", "*")
        wheel = not kb and self.val("Button") in WHEEL
        if wheel:
            self.set("Trigger", "Tap")
        mode = self.val("Trigger")
        self.device.select(None if kb else self.val("Button"), self.config["rules"])
        for name, visible in (("Button", not kb), ("Shortcut", mixed or kb),
                              ("Trigger", not kb and not wheel), ("App", not kb),
                              ("Detail", mode in ("Gesture", "Chord"))):
            if visible:
                self.rows[name].grid(pady=1 if self.compact else 3)
            else:
                self.rows[name].grid_remove()
        if not kb and not wheel:
            self.rows["Trigger"].grid_configure(columnspan=1 if mode in ("Gesture","Chord") else 2)
        for selected, tab in self.tabs.items():
            tab.configure(bg="white" if selected == source else BG,
                          fg=TEAL if selected == source else MUTED)
        for key, enabled, state in (("Button", not kb, "readonly"),
                                    ("Trigger", not kb, "readonly"),
                                    ("Shortcut", kb or mixed, "normal"),
                                    ("App", not kb, "normal")):
            self.fields[key][1].configure(state=state if enabled else "disabled")
        self.fields["Shortcut"][2].configure(text="Modifiers" if mixed else "Shortcut")
        self.fields["Detail"][2].configure(text={"Chord": "Then", "Gesture": "Path"}.get(mode, "Detail"))
        detail = self.fields["Detail"][1]
        detail.configure(values=self.controls if mode == "Chord" else ("U", "D", "L", "R", "UR", "DL"),
                         state="readonly" if mode == "Chord" else "normal" if mode == "Gesture" else "disabled")
        if event and event.widget == self.fields["Trigger"][1]:
            second = next((n for n in ("WheelUp", *self.controls)
                           if n in self.controls and n != self.val("Button")), "")
            self.set("Detail", {"Chord": second, "Gesture": "U"}.get(mode, ""))
        text = ("Global shortcut, e.g. ctrl+shift+j." if kb else HINTS[mode])
        text += ("\nModifiers: ctrl, shift, alt, win. Join with +." if mixed else
                 "\nApp: * for all, or a name like chrome.exe." if not kb else
                 "\nRelease modifiers for shortcut playback.")
        if mode=="Gesture" and not kb:
            self.draw_button.pack(side="right",padx=5)
            text = f"Hold {self.val('Button')}, move {self.config['step']} px per turn, then release.\nU up · D down · L left · R right"
        else:
            self.draw_button.pack_forget()
        if mode == "Chord":
            text = f"Hold {self.val('Button')} and press {self.val('Detail')}.\nThe second button runs the action immediately."
        self.tip = "One action per wheel event." if wheel else text
        self.preview_clash()

    def action_kind(self, kind):
        if kind == "Preset" and self.val("Preset") not in PRESETS:
            self.templates()
            return
        if kind == "Preset" or (kind == "Custom" and self.kind == "Preset" and self.val("Preset") in PRESETS):
            raw = PRESETS[self.val("Preset")]
            self.steps.configure(state="normal")
            self.steps.delete("1.0", "end")
            self.steps.insert("1.0", preset_preview(raw) if kind=="Preset" else raw)
            self.steps.edit_reset()
            self.steps.edit_modified(False)
        self.kind = kind
        for name, tab in self.action_tabs.items():
            tab.configure(bg="white" if name == kind else BG, fg=TEAL if name == kind else MUTED)
        for field, show in (("Preset", kind == "Preset"), ("Playback", kind != "Preset")):
            if show:
                self.rows[field].grid(pady=1 if self.compact else 3)
            else:
                self.rows[field].grid_remove()
        editable = kind == "Custom"
        self.steps.configure(state="normal" if editable else "disabled",
                             font=("Segoe UI" if kind=="Preset" else "Consolas", -round(14*self.scale)),
                             wrap="word" if kind=="Preset" else "char",
                             bg="#f1f1fb" if editable else "#f6f7fb")
        self.step_title.configure(text={"Custom":"CUSTOM STEPS", "Preset":"PRESET PREVIEW",
                                        "Recording":"RECORDED MACRO"}[kind])
        self.action_tool.configure(text="Add step…" if editable else "Search presets" if kind=="Preset" else "Edit steps",
                                   command=self.add_step if editable else self.templates if kind=="Preset"
                                   else lambda: self.action_kind("Custom"))
        if editable:
            self.steps.mark_set("insert", "end-1c")
        self.preview_clash()

    def script(self, value):
        kind, speed, value = unpack(value)
        preset = next((k for k,v in PRESETS.items() if v == value), "Custom")
        self.set("Playback", speed)
        self.steps.configure(state="normal")
        self.steps.delete("1.0", "end")
        self.steps.insert("1.0", value)
        self.steps.edit_reset()
        self.steps.edit_modified(False)
        self.kind = "Custom"
        self.set("Preset", preset)
        self.action_kind(kind or ("Preset" if preset in PRESETS and speed == "Recorded" else "Custom"))

    def add_step(self):
        w = dialog(self.root, "Build a custom action")
        label(w,"Add an action step",14,bold=True).pack(anchor="w")
        choices = {"Preset": ("", "Volume up"), "Shortcut": ("keys ", "ctrl+shift+t"),
                   "Type text": ("text ", "Hello"), "Wait (ms)": ("wait ", "250"),
                   "Mouse click": ("click ", "Middle"), "Open app or URL": ("open ", "calc.exe"),
                   "Brightness change": ("light ", "-10")}
        step = ttk.Combobox(w, values=tuple(choices), state="readonly")
        step.pack(fill="x",pady=8)
        step.current(0)
        value = ttk.Combobox(w, width=42)
        value.pack(fill="x")
        def change(event=None):
            options = tuple(PRESETS) if step.get()=="Preset" else BUTTONS+WHEEL if step.get()=="Mouse click" else ()
            value.configure(values=options, state="readonly" if options else "normal")
            value.set(choices[step.get()][1])
        step.bind("<<ComboboxSelected>>",change)
        change()
        def insert(replace):
            script = (PRESETS[value.get()] if step.get()=="Preset" else
                      choices[step.get()][0]+value.get().strip())
            prefix = "" if replace else self.steps.get("1.0","end-1c").strip()
            text = prefix+"\n"+script if prefix else script
            try:
                parse(text)
            except ValueError as exc:
                messagebox.showerror("Check the new step", str(exc), parent=w)
                return
            if replace:
                self.steps.delete("1.0","end")
            self.steps.insert("end-1c", ("\n" if prefix else "")+script)
            self.steps.see("end")
            w.destroy()
        bar = box(w)
        bar.pack(fill="x",pady=(14,0))
        button(bar,"Replace steps",lambda: insert(True)).pack(side="left")
        button(bar,"Append step",lambda: insert(False),True).pack(side="right")

    def combos(self):
        if not self.may_leave():
            return
        w = dialog(self.root,"Create a button combo")
        label(w,"Hold one button, press another",15,bold=True).pack(anchor="w")
        label(w,"Both actions are added together. Other buttons keep their assignments.",
              color=MUTED).pack(anchor="w", pady=(3,12))
        options = tuple(dict.fromkeys((*self.controls, "Left", "Forward", "Back")))
        grid = box(w)
        grid.pack(fill="x")
        def pick(row, column, options, default, width):
            field = ttk.Combobox(grid,values=options,width=width,state="readonly")
            field.grid(row=row,column=column,padx=(0,8),pady=4,sticky="ew")
            field.set(default)
            return field
        label(grid,"Hold",bold=True).grid(row=0,column=0,sticky="w")
        leader = pick(0,1,[b for b in options if b not in WHEEL],"Left",14)
        label(grid,"While held",color=MUTED).grid(row=1,column=1,sticky="w")
        label(grid,"Run this preset",color=MUTED).grid(row=1,column=2,sticky="w")
        pairs = []
        for i,(b,preset) in enumerate((("Forward","Volume up"),("Back","Volume down")),2):
            label(grid,"Press" if i==2 else "Or press",bold=True).grid(row=i,column=0,sticky="w",padx=(0,15))
            pairs.append((pick(i,1,options if i==2 else ("None",*options),b,14),
                          pick(i,2,tuple(PRESETS),preset,27)))
        label(grid,"In app",bold=True).grid(row=4,column=0,sticky="w")
        app = ttk.Entry(grid,width=14)
        app.grid(row=4,column=1,sticky="ew",padx=(0,8),pady=5)
        app.insert(0,"*")
        label(grid,"* for all, or e.g. chrome.exe",color=MUTED).grid(row=4,column=2,sticky="w")
        note = label(w,"",color=MUTED,wraplength=480,justify="left",height=3)
        note.pack(anchor="w",pady=(6,10))
        def explain(event=None):
            primary = leader.get() in ("Left","Right")
            note.configure(text=("A primary button used only for combos still clicks and drags normally. "
                                 "Hold it over an empty area to avoid clicking something." if primary else
                                 "Hold the first button and tap a second button. Release the first button when done."))
        explain()
        leader.bind("<<ComboboxSelected>>",explain)
        def apply():
            actions = [(b.get(),PRESETS[a.get()]) for b,a in pairs if b.get()!="None"]
            try:
                data, index, replaced = combo_plan(self.config, leader.get(), actions, app.get().strip())
                if replaced:
                    details = "\n".join(f"{r[1]} · {r[2]} → {title(r[3])}" for r in replaced)
                    if not messagebox.askyesno("Replace existing assignments?",
                            "These assignments would be replaced.\n\n"+details,parent=w,default="no"):
                        return
                self.commit(data,index)
                w.destroy()
            except (ValueError,OSError) as exc:
                messagebox.showerror("Check this combo",str(exc),parent=w)
        bar = box(w)
        bar.pack(fill="x")
        button(bar,"Cancel",w.destroy).pack(side="left")
        button(bar,"Save combos & enable",apply,True).pack(side="right")
        w.bind("<Escape>",lambda e:w.destroy())

    def draw_gesture(self):
        w = dialog(self.root, "Draw a gesture")
        label(w,"Draw a path with the left button",14,bold=True).pack(anchor="w")
        step = self.config["step"]
        label(w,f"Move at least {step} pixels per turn. Release to preview.",color=MUTED).pack(anchor="w")
        pad = tk.Canvas(w,width=465,height=260,bg=PANEL,highlightthickness=0,cursor="crosshair")
        pad.pack(pady=10)
        status = label(w,"Try moving up, then right.",bold=True)
        status.pack(anchor="w")
        path = ""
        def begin(e):
            nonlocal path
            pad.delete("all")
            path = ""
            pad.anchor_point = pad.last = (e.x,e.y)
            status.configure(text="Move to begin…")
            use.configure(state="disabled")
        def move(e):
            nonlocal path
            if not hasattr(pad,"last"):
                return
            pad.create_line(*pad.last,e.x,e.y,width=4,capstyle="round",fill=MINT)
            pad.last = e.x,e.y
            x,y = pad.anchor_point
            new = extend_path(path,e.x-x,e.y-y,step)
            if new is not None:
                path = new
                pad.anchor_point = pad.last
                status.configure(text=f"Gesture   {path}" if len(path)<=12 else "Too many turns. Try a shorter path.")
        def finish(e):
            move(e)
            if 0<len(path)<=12:
                use.configure(state="normal")
            elif not path:
                status.configure(text="Too short. Draw a longer path or lower Timing → Gesture step.")
        def accept():
            self.set("Detail",path)
            self.adapt()
            w.destroy()
        use = button(w,"Use this path",accept,True)
        use.configure(state="disabled")
        use.pack(pady=(10,0))
        pad.bind("<ButtonPress-1>",begin)
        pad.bind("<B1-Motion>",move)
        pad.bind("<ButtonRelease-1>",finish)

    def refresh(self):
        self.filter.set("")
        self.table.delete(*getattr(self, "row_ids", ()))
        self.row_ids = tuple(str(i) for i in range(len(self.config["rules"])))
        self.count.configure(text=f"Bindings · {len(self.row_ids)}")
        for i, (app, btn, mode, value) in enumerate(self.config["rules"]):
            name = title(value)
            self.table.insert("", "end", iid=str(i), values=(btn.removeprefix("Key "), mode,
                              name, "All" if app == "*" else app))

    def selected(self, event):
        rows = self.table.selection()
        if rows and self.index != int(rows[0]):
            if self.may_leave():
                self.load(int(rows[0]))
            elif self.index is None:
                self.table.selection_remove(*rows)
            else:
                self.table.selection_set(str(self.index))

    def load(self, i):
        if i is not None and str(i) not in self.table.get_children():
            self.filter.set("")
        self.index = i
        self.title.configure(text="New binding" if i is None else "Edit binding")
        if i is None:
            self.table.selection_remove(*self.table.selection())
            btn = "Middle" if "Middle" in self.controls else self.controls[0]
            app, mode, value = "*", "Tap", "switch"
        else:
            self.table.selection_set(str(i))
            self.table.see(str(i))
            app, btn, mode, value = self.config["rules"][i]
        source, shortcut = "Mouse", ""
        if btn.startswith("Key "):
            source, shortcut, btn = "Keyboard", btn[4:], "Back"
        elif "+" in btn:
            source = "Mixed"
            shortcut, btn = btn.rsplit("+", 1)
        trigger, _, detail = mode.partition(" ")
        for name, val in (("Source", source), ("Button", btn), ("Shortcut", shortcut),
                          ("Trigger", trigger), ("Detail", detail), ("App", app)):
            self.set(name, val)
        self.adapt()
        self.script(value)
        self.original = self.draft()

    def duplicate(self):
        if self.index is not None:
            self.index = None
            self.table.selection_remove(*self.table.selection())
            self.title.configure(text="New binding")
            self.preview_clash()

    def device_list(self, devices):
        self.connected = {m.key: m for m in devices}
        self.keys = ["", *self.connected]
        names = [f"All mice  ·  {len(self.connected)} connected" if devices else "All mice  ·  Shared profile"]
        custom = len(self.connected.keys() & self.profiles.keys())
        if custom:
            names[0] += f" · {custom} custom"
        names.extend(("Custom · " if m.key in self.profiles else "") + m.caption
                     for m in self.connected.values())
        if self.scope and self.scope not in self.connected:
            self.keys.append(self.scope)
            names.append("Disconnected · "+self.scope[:5])
        self.devices.configure(values=names)
        self.devices.current(self.keys.index(self.scope))
        self.map_controls()

    def map_controls(self):
        selected = self.connected.get(self.scope)
        if selected:
            available = selected.controls
        else:
            available = tuple(dict.fromkeys(b for m in self.connected.values() for b in m.controls))
        self.controls = available or BUTTONS + WHEEL
        self.fields["Button"][1].configure(values=self.controls)
        if self.val("Trigger") == "Chord":
            self.fields["Detail"][1].configure(values=self.controls)
        self.device.configure_mouse(self.controls, self.seen.get(self.scope, ()))
        if hasattr(self, "original"):
            self.device.select(self.device.target, self.config["rules"])
            self.preview_clash()
        self.tabs["Keyboard"].configure(state="disabled" if self.scope else "normal")
        self.reset_button.configure(state="normal" if self.scope in self.profiles else "disabled")

    def switch_scope(self, key):
        if key == self.scope:
            return
        if not self.may_leave():
            self.devices.current(self.keys.index(self.scope))
            return
        self.scope = key
        self.config = self.profiles.get(key, mouse_only(self.shared)) if key else self.shared
        self.device_list(list(self.connected.values()))
        self.filter.set("")
        self.refresh()
        first = next((i for i,row in enumerate(self.config["rules"])
                      if row[1].split("+")[-1] in self.controls), None)
        self.load(first)
        self.message.set("Editing shared bindings." if not key else
                         "Custom profile for this mouse." if key in self.profiles else
                         "Using shared bindings. Save to create a separate profile for this mouse.")

    def inherit(self):
        if self.scope in self.profiles and messagebox.askyesno(
                "Use shared bindings?", "Remove this mouse’s custom profile and use shared bindings?"):
            try:
                profiles = {k:v for k,v in self.profiles.items() if k != self.scope}
                write_config(CONFIG, dict(self.shared, devices=profiles))
                self.profiles = profiles
                self.config = mouse_only(self.shared)
                self.device_list(list(self.connected.values()))
                self.filter.set("")
                self.refresh()
                self.load(None)
                self.apply()
            except (ValueError, OSError) as exc:
                messagebox.showerror("Could not update profile", str(exc))

    def identify(self):
        if self.service and self.service.listener:
            self.service.identify()
            prompt = "Move the mouse you want to edit within six seconds."
            self.message.set(prompt)
            def expired():
                if self.message.get() == prompt:
                    self.message.set("No mouse reported movement. Try Identify again.")
            self.root.after(6250, expired)
        else:
            self.message.set("Device identification is unavailable. Shared mappings still work.")

    def observed(self, key, name):
        if key not in self.connected:
            return
        self.seen.setdefault(key, set()).add(name)
        self.seen.setdefault("", set()).add(name)
        if self.scope in ("",key) and name in self.device.points:
            self.device.seen.add(name)
            if name.startswith("Button"):
                self.device.itemconfigure("text"+name, fill=MINT, text="B"+name[6:]+" •")
                if self.val("Button") == name:
                    self.preview_clash()
        if not self.active and name not in ("Left","Right") and self.root.state() == "normal":
            self.message.set(f"{self.connected[key].name[:25]} · {key[:5]}   /   {name}")

    def filter_rows(self, *args):
        term = self.filter.get()
        shown = 0
        for i, row in enumerate(self.config["rules"]):
            iid = str(i)
            if not self.table.exists(iid):
                continue
            if matches(term, *row, title(row[-1]), keywords(row[-1])):
                self.table.move(iid, "", "end")
                shown += 1
            else:
                self.table.detach(iid)
        self.count.configure(text=f"Bindings · {shown}")

    def proposal(self):
        source, btn = self.val("Source"), self.val("Button")
        hotkey = self.val("Shortcut").lower().replace(" ", "")
        if source == "Keyboard":
            btn = "Key " + hotkey
        elif source == "Mixed":
            parts = hotkey.split("+")
            if not all(p in MODS for p in parts) or len(set(parts)) != len(parts):
                raise ValueError("Use modifiers such as ctrl+shift")
            btn = "+".join([m for m in MODS if m in parts]+[btn])
        mode = self.val("Trigger")
        if mode == "Chord":
            mode += " " + self.val("Detail")
        elif mode == "Gesture":
            mode += " " + self.val("Detail").upper().replace(" ", "")
        script = (PRESETS.get(self.val("Preset"), "") if self.kind == "Preset"
                  else self.steps.get("1.0", "end").strip())
        if self.kind != "Preset" and script.startswith(("source ", "speed ")):
            raise ValueError("Use the action tabs and Timing menu above to set the source and speed.")
        if self.kind != "Preset" and self.val("Playback") != "Recorded":
            script = "speed " + self.val("Playback") + "\n" + script
        if self.kind != "Preset":
            script = "source " + self.kind + "\n" + script
        return [self.val("App").lower() or "*", btn, mode, script]

    def preview_clash(self, *args):
        if not hasattr(self, "steps") or not hasattr(self, "tip"):
            return
        try:
            hits = conflicts(self.config["rules"], self.proposal(), self.index)
        except ValueError:
            hits = []
        if hits:
            old = self.config["rules"][hits[0]]
            extra = f" + {len(hits)-1} more" if len(hits)>1 else ""
            self.hint.configure(fg="#98430b", text=f"Already assigned · {title(old[3])[:30]}{extra}")
            self.save_button.configure(text="Review conflict…")
        else:
            tip = self.tip
            button_name = self.val("Button")
            if self.val("Source") != "Keyboard":
                if self.connected and button_name not in self.controls:
                    tip = f"{button_name} is absent from this map. Choose an available button."
                elif button_name.startswith("Button") and button_name not in self.device.seen:
                    tip = "Unconfirmed input. Press this button to test its signal."
            self.hint.configure(fg=MUTED, text=tip.splitlines()[0] if self.compact else tip)
            self.save_button.configure(text="Save & enable")

    def resolve(self, hits, row):
        w = dialog(self.root, "Review conflicting shortcuts")
        label(w,"This trigger is already in use",15,bold=True).pack(anchor="w")
        label(w,"Current assignments",color=MUTED,bold=True).pack(anchor="w", pady=(12,4))
        entries = tk.Listbox(w, height=min(len(hits),6), width=78, exportselection=False,
                             relief="flat", bg=BG, fg=INK, selectbackground=TEAL)
        entries.pack(fill="x")
        def summary(r):
            app, key, mode, script = r
            return f"{key}  ·  {mode}  ·  {'All apps' if app=='*' else app}    →    {title(script)}"
        for i in hits:
            entries.insert("end", summary(self.config["rules"][i]))
        entries.selection_set(0)
        label(w,"New assignment",color=MUTED,bold=True).pack(anchor="w", pady=(12,4))
        label(w,summary(row),bold=True,wraplength=575,justify="left").pack(anchor="w")
        compare = box(w)
        compare.pack(fill="both", expand=True, pady=8)
        compare.columnconfigure((0,1), weight=1, uniform="steps")
        compare.rowconfigure(1, weight=1)
        def panel(column, caption):
            label(compare, caption, color=TEAL, bold=True).grid(row=0, column=column, sticky="w")
            field = tk.Text(compare,height=6,width=32,bg=BG,relief="flat",wrap="word",padx=10,pady=8)
            field.grid(row=1,column=column,sticky="nsew",padx=(0,6) if not column else (0,0))
            return field
        details = panel(0,"Current steps")
        proposed = panel(1,"Proposed steps")
        proposed.insert("1.0",row[-1])
        proposed.configure(state="disabled")
        def describe(event=None):
            pos = entries.curselection() or (0,)
            existing = self.config["rules"][hits[pos[0]]]
            details.configure(state="normal")
            details.delete("1.0","end")
            details.insert("1.0",existing[-1])
            details.configure(state="disabled")
        entries.bind("<<ListboxSelect>>",describe)
        describe()
        reason = ("Instant uses the entire button. It cannot share other triggers." if
                  any(r[2]=="Instant" for r in [row]+[self.config["rules"][i] for i in hits]) else
                  "Hold and Repeat share a timer." if self.config["rules"][hits[0]][2]!=row[2] else
                  "Only one action can use this trigger in the same app.")
        label(w,reason, color=MUTED).pack(anchor="w")
        if self.index is not None and self.index not in hits:
            original = self.config["rules"][self.index]
            label(w, f"Keeping {original[1]} · {original[2]} unchanged.",color=MUTED).pack(anchor="w")
        answer = []
        entries_index = [0]
        def done(value):
            entries_index[0] = (entries.curselection() or (0,))[0]
            answer.append(value)
            w.destroy()
        bar = box(w)
        bar.pack(fill="x",pady=(14,0))
        button(bar,"Keep editing",w.destroy).pack(side="left")
        button(bar,"View existing",lambda:done("view")).pack(side="left",padx=6)
        action = "Replace & enable" if len(hits) == 1 else f"Replace all {len(hits)} & enable"
        button(bar,action,lambda:done("replace"),True).pack(side="right")
        w.bind("<Escape>",lambda e:w.destroy())
        self.root.wait_window(w)
        if answer == ["view"] and self.may_leave():
            self.load(hits[entries_index[0]])
        return answer == ["replace"]

    def save(self):
        try:
            row = self.proposal()
            parse(row[-1])
            btn = row[1]
            hits = conflicts(self.config["rules"], row, self.index)
            if hits and not self.resolve(hits, row):
                return
            data = copy.deepcopy(self.config)
            data["rules"], i = merge(data["rules"], row, self.index, replace=bool(hits))
            validate(data)
            if (btn.split("+")[-1] in ("Left", "Right") and not row[2].startswith("Chord ")
                    and not messagebox.askokcancel(
                    "Primary button", "This intercepts native clicks and dragging. "
                    "Ctrl+Alt+F8 pauses MouseChord. Continue?")):
                return
            self.commit(data, i)
        except Exception as exc:
            messagebox.showerror("Check this binding", str(exc))

    def commit(self, data, i=None):
        if self.scope:
            if "devices" in data or any(r[1].startswith("Key ") for r in data["rules"]):
                raise ValueError("Choose All mice to import keyboard shortcuts or multiple profiles.")
            shared, profiles = self.shared, {**self.profiles, self.scope: data}
        else:
            shared = {k:v for k,v in data.items() if k != "devices"}
            profiles = data.get("devices", self.profiles)
        write_config(CONFIG, dict(shared, devices=profiles))
        self.shared, self.profiles = shared, profiles
        self.config = self.profiles.get(self.scope, self.shared)
        self.device_list(list(self.connected.values()))
        self.refresh()
        self.load(i)
        self.apply()

    def delete(self):
        if self.index is None:
            return
        app, btn, trigger, script = self.config["rules"][self.index]
        if messagebox.askyesno("Remove binding", f"Remove {btn} · {trigger} in {app if app!='*' else 'all apps'}?\n{title(script)}"):
            data = copy.deepcopy(self.config)
            del data["rules"][self.index]
            try:
                self.commit(data)
            except (ValueError, OSError) as exc:
                messagebox.showerror("Could not remove binding", str(exc))

    def layouts(self):
        if not self.may_leave():
            return
        w = dialog(self.root, "Choose a starter layout")
        label(w, "Starter layouts", 15, bold=True).pack(anchor="w")
        label(w, "Replaces this mouse’s bindings and timing. Keyboard shortcuts stay global." if self.scope else
              "Replaces shared bindings and timing. Custom mice keep their profiles.",
              color=MUTED).pack(pady=(3, 12))
        name = tk.StringVar(value="Instant app switch")
        picker = ttk.Combobox(w, values=tuple(LAYOUTS), state="readonly", textvariable=name)
        picker.pack(fill="x")
        preview = tk.Text(w, width=64, height=12, font=("Consolas", 10), bg=BG, fg=INK,
                          relief="flat", padx=10, pady=8)
        preview.pack(pady=12)

        def show(event=None):
            preview.configure(state="normal")
            preview.delete("1.0", "end")
            for _, btn, trigger, action in LAYOUTS[name.get()] or DEFAULT["rules"]:
                if self.scope and btn.startswith("Key "):
                    continue
                title = next((k for k, v in PRESETS.items() if v == action), action)
                preview.insert("end", f"{btn:<20} {trigger:<18} {title}\n")
            preview.configure(state="disabled")

        def choose():
            if messagebox.askyesno("Replace bindings", "Apply " + name.get() + "?", parent=w):
                config = copy.deepcopy(DEFAULT)
                if LAYOUTS[name.get()]:
                    config["rules"] = copy.deepcopy(LAYOUTS[name.get()])
                try:
                    if self.scope:
                        config = mouse_only(config)
                        if not config["rules"]:
                            raise ValueError("Choose All mice for keyboard layouts.")
                    self.commit(config, 0)
                    w.destroy()
                except (ValueError, OSError) as exc:
                    messagebox.showerror("Could not apply layout", str(exc), parent=w)

        picker.bind("<<ComboboxSelected>>", show)
        show()
        button(w, "Replace & enable", choose, True).pack()

    def type_preset(self, event):
        if event.char and event.char.isalnum() and not event.state & 12:
            self.templates(event.char)
            return "break"

    def templates(self, initial=""):
        w = dialog(self.root, "Search presets")
        label(w, f"Choose an action  •  {len(PRESETS)} templates", 14, bold=True).pack(anchor="w")
        label(w, "Search by name, key or action. Double-click a result to use it.",
              color=MUTED).pack(anchor="w", pady=(3, 10))
        category = tk.StringVar(value="All categories")
        term = tk.StringVar(value=initial)
        row = box(w)
        row.pack(fill="x")
        chooser = ttk.Combobox(row, textvariable=category,
                               values=["All categories", *GROUPS], width=24, state="readonly")
        chooser.pack(side="left")
        search = ttk.Entry(row, textvariable=term, width=28)
        search.pack(side="left", padx=(8, 0))
        grid = box(w)
        grid.pack(fill="x", pady=8)
        items = tk.Listbox(grid, height=13, relief="flat", bg=BG, fg=INK, selectbackground=TEAL,
                           font=("Segoe UI", 11), exportselection=False)
        scroller = ttk.Scrollbar(grid, command=items.yview)
        scroller.pack(side="right", fill="y")
        items.configure(yscrollcommand=scroller.set)
        items.pack(fill="x", expand=True)
        tip = label(w, "", color=MUTED, wraplength=440, justify="left")
        tip.pack(anchor="w")

        def preview(event=None):
            row = items.curselection()
            tip.configure(text=preset_preview(PRESETS[items.get(row[0])]).replace("\n", "  →  ") if row else "")

        def show(*args):
            items.delete(0, "end")
            for name, value in GROUPS.get(category.get(), PRESETS).items():
                if matches(term.get(), name, value, keywords(value)):
                    items.insert("end", name)
            if items.size():
                items.selection_set(0)
            preview()
            if not items.size():
                tip.configure(text="No presets match. Try another word or category.")

        def use(event=None):
            row = items.curselection()
            if row:
                self.script(PRESETS[items.get(row[0])])
                w.destroy()

        items.bind("<<ListboxSelect>>", preview)
        items.bind("<Double-Button-1>", use)
        search.bind("<Return>", use)
        items.bind("<Return>", use)
        w.bind("<Escape>", lambda e: w.destroy())
        term.trace_add("write", show)
        category.trace_add("write", show)
        button(w, "Use template", use, True).pack(pady=(12, 0))
        show()
        search.focus_set()
        search.icursor("end")

    def recorder(self):
        resume = self.active
        self.request(None)
        window = record(self.root, lambda value: self.script("source Recording\n"+value))
        def restore(e):
            if e.widget == window and resume and not self.closed:
                self.apply()
        window.bind("<Destroy>", restore, add="+")

    def timing(self):
        if not self.may_leave():
            return
        w = dialog(self.root, "Timing and movement")
        entries = {}
        for key, title in (("gap", "Click window • ms"), ("hold", "Long press • ms"),
                           ("rate", "Repeat interval • ms"), ("step", "Gesture step • pixels")):
            row = box(w)
            row.pack(fill="x", pady=5)
            label(row, title, width=24, anchor="w").pack(side="left")
            var = tk.StringVar(value=str(self.config[key]))
            ttk.Entry(row, textvariable=var, width=9).pack(side="right")
            entries[key] = var

        def save_timing():
            try:
                data = dict(self.config, **{k: int(v.get()) for k, v in entries.items()})
                self.commit(data, self.index)
                w.destroy()
            except Exception as exc:
                messagebox.showerror("Check timing", str(exc), parent=w)

        button(w, "Save & enable", save_timing, True).pack(fill="x", pady=(12, 0))

    def export(self):
        path = filedialog.asksaveasfilename(defaultextension=".json", initialfile="mousechord.json")
        if path:
            try:
                write_config(Path(path), self.config if self.scope else
                             dict(self.shared, devices=self.profiles))
            except (OSError, ValueError) as exc:
                messagebox.showerror("Could not export", str(exc))

    def import_file(self):
        if not self.may_leave():
            return
        path = filedialog.askopenfilename(filetypes=[("MouseChord profiles", "*.json")])
        if not path:
            return
        try:
            data = read_config(Path(path))
            w = dialog(self.root, "Review before enabling")
            label(w, "Only import profiles you trust. Actions can open files and send input.",
                  bold=True).pack()
            if "devices" in data and not self.scope:
                label(w, "This backup replaces shared bindings and all saved mouse profiles.", color=MUTED).pack()
            text = tk.Text(w, width=76, height=18, wrap="word")
            text.insert("1.0", json.dumps(data, indent=2, ensure_ascii=False))
            text.configure(state="disabled")
            text.pack(pady=10)

            def accept():
                try:
                    self.commit(data, 0 if data["rules"] else None)
                    w.destroy()
                except (ValueError, OSError) as exc:
                    messagebox.showerror("Could not save profile", str(exc), parent=w)

            button(w, "Replace bindings & enable", accept, True).pack()
        except Exception as exc:
            messagebox.showerror("Could not import", str(exc))

    def help(self):
        w = dialog(self.root, "MouseChord quick guide")
        label(w, "One action per line", 15, bold=True).pack(anchor="w")
        label(w, "Identify a mouse by moving it. All mice contains global keyboard shortcuts.\n"
                 "Ctrl+K searches presets. Ctrl+F finds your saved bindings.\n"
                 "A preset replaces the editor. You can then add more steps.\n"
                 "Instant skips waits. Keep delays restores the original timing.\n"
                 "Save & enable applies the entire saved list. Close to hide. Quit exits.", justify="left").pack(anchor="w")
        examples = [
            ("switch", "Alt down, Tab down, Tab up, Alt up"),
            ("confirm", "Switch, then Enter only for a recognized persistent switcher"),
            ("down alt  /  up alt", "Separate lines to press and release a key"),
            ("keys ctrl+shift+t", "Send a keyboard combination"),
            ("click Middle", "Click at the pointer, or use WheelUp / WheelDown"),
            ("wait 250", "Pause in milliseconds (0 to 10000)"),
            ("text Hello", "Type Unicode text"),
            ("light -10", "Change supported internal display brightness"),
            ("open calc.exe", "Open an app, file or URL"),
            ("noop", "Block an input"),
        ]
        for example, explanation in examples:
            row = box(w)
            row.pack(fill="x", pady=3)
            label(row, example, color=TEAL, bold=True, width=20, anchor="w").pack(side="left")
            label(row, explanation).pack(side="left")
        label(w, "Create combo pairs Left with Forward and Back for volume.\n"
                 "Ctrl+Alt+F8 pauses all bindings. Minimize to keep remapping.",
              color=MUTED, justify="left").pack(anchor="w", pady=(12, 0))

    def live_test(self):
        if self.tester:
            self.tester.w.lift()
            return
        from mousechord.tester import LiveTest
        self.tester = LiveTest(self)

    def show(self):
        self.root.deiconify()
        self.root.lift()
        modal = self.root.grab_current()
        (modal or self.root).focus_force()

    def hide(self):
        if not self.tray or not self.tray.update(self.active, self.startup.get()):
            self.show()
            self.message.set("Tray unavailable. Minimize instead, or use Quit to exit.")
            return
        self.root.withdraw()

    def sync_tray(self):
        if self.tray and not self.tray.update(self.active, self.startup.get()):
            if self.root.state() == "withdrawn":
                self.show()
            self.message.set("Tray unavailable. The editor will stay accessible.")

    def change_startup(self):
        try:
            desktop.set_startup(self.startup.get())
            self.start_switch.configure(text="Start with Windows")
        except (OSError, ValueError) as exc:
            self.startup.set(not self.startup.get())
            self.show()
            messagebox.showerror("Could not update startup", str(exc), parent=self.root)
        else:
            self.message.set("Launch in the tray at sign-in." if self.startup.get()
                             else "Start with Windows is off.")
        self.sync_tray()

    def tray_event(self, cmd):
        if cmd == "open":
            self.show()
        elif cmd == "restart":
            self.sync_tray()
        elif cmd == "quit":
            self.exit()
        elif cmd == "startup":
            self.startup.set(not self.startup.get())
            self.change_startup()
        elif cmd == "pause":
            if self.tester and self.tester.session.state != "Stopped":
                self.request(None)
                return
            if self.root.grab_current() and not self.active:
                self.show()
                self.message.set("Close the dialog before enabling bindings.")
            else:
                self.pause()

    def request(self, config):
        if self.service:
            try:
                self.service.request(config)
            except (RuntimeError, OSError) as exc:
                self.show()
                self.message.set(str(exc))

    def apply(self):
        self.request(dict(self.shared, devices=self.profiles))

    def pause(self):
        self.request(None if self.active else dict(self.shared, devices=self.profiles))

    def poll(self):
        if self.closed:
            return
        if self.tray:
            for _ in range(10):
                try:
                    cmd = self.tray.commands.get_nowait()
                except queue.Empty:
                    break
                self.tray_event(cmd)
                if self.closed:
                    return
        try:
            for _ in range(30):
                state, message = self.service.status.get_nowait()
                if state == "devices":
                    self.device_list(message)
                    continue
                if state == "observed":
                    self.observed(*message)
                    continue
                if state == "identified":
                    if message in self.connected and not self.root.grab_current():
                        self.switch_scope(message)
                        if self.scope == message:
                            self.message.set("Identified " + self.connected[message].caption)
                    continue
                self.message.set(message)
                if state != "notice":
                    self.active = state == "active"
                    self.toggle.configure(text="Pause" if self.active else "Enable")
                    self.badge.configure(text="●   ACTIVE" if self.active else "PREVIEW" if state=="preview" else "●   PAUSED",
                                         fg="#067d69" if self.active else MUTED)
                    self.sync_tray()
                    if state == "error":
                        self.show()
        except queue.Empty:
            pass
        self.poll_id = self.root.after(120, self.poll)

    def exit(self):
        if self.closed:
            return
        if not self.check and self.draft() != self.original:
            self.show()
            if not self.may_leave():
                return
        self.closed = True
        if self.poll_id:
            self.root.after_cancel(self.poll_id)
        if self.tray:
            self.tray.close()
        if self.service:
            self.service.stop()
        self.root.destroy()


def main():
    check = "--check" in sys.argv
    hidden = "--tray" in sys.argv and not check
    handle = winio.one_instance() if not check else None
    if not check and not handle:
        if not hidden and not desktop.show_existing():
            winio.user.MessageBoxW(None, "MouseChord is already running. Check the tray.", "MouseChord", 0)
        return
    enable_dpi()
    root = tk.Tk()
    if check or hidden:
        root.withdraw()
    try:
        editor = Editor(root, check, hidden)
        if check:
            validate(editor.config)
            for i in range(len(editor.config["rules"])):
                editor.load(i)
            editor.load(None)
            root.update_idletasks()
            editor.exit()
            print(f"Editor startup OK. {len(PRESETS)} templates available.")
        else:
            root.mainloop()
    finally:
        if handle:
            winio.close(handle)


if __name__ == "__main__":
    main()
