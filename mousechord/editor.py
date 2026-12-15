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
                    compile_rules, extend_path, parse, shortcut as parse_shortcut, unpack)
from mousechord import winio
from mousechord.devices import mouse_only
from mousechord.bindings import title, matches, conflicts, merge, keywords, combo_plan, preview as preset_preview
from mousechord.interface import enable_dpi, scale_for, apply_style
from mousechord import desktop, __version__
from mousechord.device import DeviceMap, MINT, PANEL, pill
from mousechord.recorder import capture_shortcut, record
from mousechord.templates import ACTIONS as PRESETS, GROUPS, QUICK_PRESETS

HOME = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData/Local")) / "MouseChord"
CONFIG = HOME / "bindings.json"
CUSTOM_LAYOUTS = HOME / "layouts.json"
_DEFAULT_LAYOUTS = CUSTOM_LAYOUTS
ACTIVE_STATE = HOME / "state.json"
_DEFAULT_STATE = ACTIVE_STATE
CUSTOM_PRESET_LABEL = "Choose a preset…"
INK, MUTED, TEAL, BG = "#1d2237", "#5b637c", "#5945dc", "#eef0f7"
KINDS = ("Mouse", "Keyboard", "Mixed")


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


def _write_json(path, payload):
    text = json.dumps(payload, indent=2, ensure_ascii=False)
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


def write_config(path, data):
    _write_json(path, validate(data))


def read_layouts(path=None):
    target = CUSTOM_LAYOUTS if path is None else path
    if not target.exists():
        return {}
    if target.stat().st_size > 2_000_000:
        raise ValueError("Layouts file exceeds 2 MB")
    raw = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("Expected saved layouts mapping")
    cleaned = {}
    for name, layout in raw.items():
        if not isinstance(name, str) or not name.strip() or not isinstance(layout, dict) or "devices" in layout:
            raise ValueError("Invalid saved layout")
        cleaned[name.strip()] = validate(copy.deepcopy(layout))
    return cleaned


def write_layouts(items, path=None):
    target = CUSTOM_LAYOUTS if path is None else path
    cleaned = {}
    for name, layout in items.items():
        title_text = name.strip()
        if not title_text or len(title_text) > 60:
            raise ValueError("Enter a config name between 1 and 60 characters.")
        if not isinstance(layout, dict) or "devices" in layout:
            raise ValueError("Invalid config data")
        cleaned[title_text] = validate(copy.deepcopy(layout))
    _write_json(target, cleaned)


def next_config_name(existing):
    taken = {k.casefold() for k in existing}
    n = 1
    while f"config {n}" in taken:
        n += 1
    return f"Config {n}"


def read_active_config(path=None):
    target = ACTIVE_STATE if path is None else path
    if not target.exists():
        return None
    raw = json.loads(target.read_text(encoding="utf-8"))
    if isinstance(raw, dict):
        val = raw.get("active")
        return val.strip() if isinstance(val, str) and val.strip() else None
    return None


def write_active_config(name, path=None):
    target = ACTIVE_STATE if path is None else path
    _write_json(target, {"active": name})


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
        self.saved_configs = {}
        self.active_config = None
        if not check:
            try:
                self.saved_configs = read_layouts()
            except Exception:
                self.saved_configs = {}
            try:
                active = read_active_config()
                if active and active in self.saved_configs:
                    self.active_config = active
            except Exception:
                self.active_config = None
            if self.active_config is None and self.config["rules"]:
                snap = self._clean_profile(self.config)
                matched = next((n for n, cfg in self.saved_configs.items()
                                if self._clean_profile(cfg) == snap), None)
                if matched:
                    self.active_config = matched
                else:
                    matched = next_config_name(self.saved_configs)
                    self.saved_configs[matched] = snap
                    self.active_config = matched
                self._save_meta()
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
        for name, fn in (("Configs", self.layouts), ("Timing", self.timing),
                         ("Reset…", self.reset_dialog), ("Import", self.import_file),
                         ("Export", self.export), ("Help", self.help)):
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
        self.share_all_button = button(row, "Apply to all", self.apply_to_all)
        self.reset_button = button(row, "Use shared", self.inherit)
        self.reset_button.pack(side="left", padx=(6,0))
        cfg_bar = box(hero, PANEL)
        cfg_bar.pack(fill="x", padx=14, pady=(0, 8))
        label(cfg_bar, "Config", -12, MUTED, True).pack(side="left", padx=(0, 6))
        self.config_var = tk.StringVar()
        self.config_picker = ttk.Combobox(cfg_bar, textvariable=self.config_var, state="readonly", width=11)
        self.config_picker.pack(side="left", fill="x", expand=True)
        self.config_picker.bind("<<ComboboxSelected>>", self._on_pick_config)
        self.config_entries = {}
        self.config_badge = tk.Label(cfg_bar, text="Empty", font=("Segoe UI", -11, "bold"),
                                     bg="#f1f2f8", fg=MUTED, padx=5, pady=2)
        self.config_badge.pack(side="left", padx=(5, 0))
        self.save_cfg_btn = button(cfg_bar, "Save", self.save_active_config)
        self.save_cfg_btn.configure(padx=6, pady=2)
        self.save_cfg_btn.pack(side="left", padx=(5, 0))
        self.new_cfg_btn = button(cfg_bar, "+ Config 1", self.save_as_new_config)
        self.new_cfg_btn.configure(padx=6, pady=2)
        self.new_cfg_btn.pack(side="left", padx=(4, 0))
        self.device = DeviceMap(hero, self.choose_button)
        self.device.pack(fill="both", expand=True)
        listing = box(left, padx=12, pady=10)
        listing.grid(row=1, column=0, sticky="nsew", pady=(14, 0))
        row = box(listing)
        row.pack(fill="x", pady=(0, 9))
        self.count = label(row, "Bindings", -14, bold=True)
        self.count.pack(side="left")
        new_btn = button(row, "+ New", self.new, True)
        new_btn.configure(padx=8, pady=4)
        new_btn.pack(side="right")
        self.copy_btn = button(row, "Copy", self.duplicate)
        self.copy_btn.configure(padx=7, pady=4)
        self.copy_btn.pack(side="right", padx=4)
        self.delete_btn = button(row, "Delete", self.delete, flat=True)
        self.delete_btn.configure(padx=6, pady=4)
        self.delete_btn.pack(side="right")
        self.reset_item_btn = button(row, "Reset button", self.reset_control, flat=True)
        self.reset_item_btn.configure(padx=6, pady=4)
        self.reset_item_btn.pack(side="right")
        self.filter = tk.StringVar()
        label(row, "Find", -13, MUTED).pack(side="left", padx=(9,4))
        search = ttk.Entry(row, width=7, textvariable=self.filter)
        search.pack(side="left", fill="x", expand=True, padx=(0,4))
        search.bind("<Escape>", lambda e: self.filter.set(""))
        for key in ("<Control-f>", "<Control-F>"):
            self.root.bind(key, lambda e: search.focus_set())
        for key in ("<Control-k>", "<Control-K>"):
            self.root.bind(key, lambda e: self.templates() if not self.root.grab_current() else None)
        for key in ("<Control-s>", "<Control-S>"):
            self.root.bind(key, lambda e: self.save() if not self.root.grab_current() else None)
        for key in ("<Control-n>", "<Control-N>"):
            self.root.bind(key, lambda e: self.new() if not self.root.grab_current() else None)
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
        self.table.bind("<Delete>", lambda e: self.delete())
        self.table.bind("<Double-Button-1>", self._focus_action_editor)
        self.table.bind("<Return>", self._focus_action_editor)
        self.table.bind("<Button-3>", self._row_menu)
        self.filter.trace_add("write", self.filter_rows)
        headline = box(right)
        headline.pack(fill="x",pady=(0,6))
        self.title = label(headline, "Edit binding", -20, bold=True)
        self.title.pack(side="left")
        self.state_badge = tk.Label(headline, text="● New", font=("Segoe UI", -11, "bold"),
                                    bg="#ebe9ff", fg="#4334b0", padx=7, pady=2)
        self.state_badge.pack(side="left", padx=(8, 0))
        button(headline,"+ Create combo",self.combos).pack(side="right")
        label(right, "1. WHEN YOU PRESS", -10, MUTED, True, anchor="w").pack(fill="x", pady=(0, 2))
        self.fields = {}
        self.rows = {}
        self.tabs = {}
        segment = box(right, BG, padx=3, pady=3)
        segment.pack(fill="x", pady=(0, 5))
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
        action_head = box(inputs)
        action_head.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(3, 1))
        label(action_head, "2. DO THIS ACTION", -10, MUTED, True, anchor="w").pack(side="left")
        self.timing_link = button(action_head, "", self.timing, flat=True)
        self.timing_link.configure(font=("Segoe UI", -11, "bold"), fg=TEAL, padx=4, pady=0)
        action_bar = box(inputs,BG,padx=3,pady=3)
        action_bar.grid(row=6,column=0,columnspan=2,sticky="ew",pady=(2,3))
        for key, text in (("Preset","Preset"),("Shortcut","Key combo"),("Custom","Custom steps"),("Recording","Record macro")):
            fn = self.recorder if key=="Recording" else lambda k=key:self.action_kind(k)
            control = button(action_bar,text,fn)
            control.configure(padx=4,pady=4)
            control.pack(side="left",fill="x",expand=True)
            self.action_tabs[key] = control
        for j,(name, options) in enumerate((("Button", BUTTONS+WHEEL), ("Shortcut", None),
                                            ("Trigger", MODES), ("Detail", ()), ("App", None),
                                            ("Preset", QUICK_PRESETS), ("Combo", None),
                                            ("Playback", tuple("Keep delays" if k=="Recorded" else k for k in SPEEDS)))):
            row = box(inputs)
            self.rows[name] = row
            if name == "Detail":
                row.grid(row=2, column=1, padx=(6,0), sticky="ew", pady=3)
            else:
                row.grid(row=j+2*(j>=5), column=0, columnspan=2, sticky="ew", pady=3)
            caption = label(row, {"Preset":"Action", "Combo":"Keys", "Playback":"Timing"}.get(name,name), -13, color=MUTED, anchor="w", width=5 if name == "Detail" else 10)
            caption.pack(side="left")
            var = tk.StringVar()
            if name == "App":
                widget = ttk.Combobox(row, values=("*",), textvariable=var, width=16,
                                      postcommand=self.refresh_app_choices)
            elif options is None:
                widget = ttk.Entry(row, textvariable=var, width=16)
            else:
                widget = ttk.Combobox(row, values=options, textvariable=var, state="readonly", width=10 if name == "Detail" else 16)
            widget.pack(side="left", fill="x", expand=True)
            if name == "Shortcut":
                self.shortcut_capture_btn = button(row, "Press…", self.capture_trigger)
                self.shortcut_capture_btn.pack(side="left", padx=(6, 0))
            if name == "Combo":
                button(row, "Press keys…", self.capture_combo).pack(side="left", padx=(6, 0))
            self.fields[name] = (var, widget, caption)
            if name in ("Button", "Trigger", "Detail"):
                widget.bind("<<ComboboxSelected>>", self.adapt)
            if name == "Preset":
                widget.bind("<<ComboboxSelected>>",
                            lambda e: self.script(PRESETS[self.val("Preset")]) if self.val("Preset") in PRESETS else None)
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
        save_bar = box(right)
        save_bar.pack(side="bottom", fill="x", pady=(10, 0))
        self.discard_btn = button(save_bar, "Discard", self.discard_draft, flat=True)
        self.discard_btn.configure(padx=8, pady=6)
        self.discard_btn.pack(side="right", padx=(6, 0))
        self.save_button = button(save_bar, "Save & enable", self.save, True)
        self.save_button.pack(side="left", fill="x", expand=True)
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
            if self.kind == "Custom":
                value = self.steps.get("1.0", "end-1c").strip()
                self.set("Preset", next((k for k, v in PRESETS.items() if v == value), "Custom"))
                self.preview_clash()

    def source(self, name):
        if name != self.val("Source"):
            self.set("Source", name)
            self.set("Shortcut", "")
            self.adapt()

    def draft(self):
        return (self.kind,tuple(self.val(k) for k in self.fields
                                if (k != "Preset" or self.kind == "Preset") and (k != "Combo" or self.kind == "Shortcut")),
                self.steps.get("1.0", "end-1c"))

    def _action_snapshot(self):
        return (self.kind, self.val("Preset") if self.kind == "Preset" else "",
                self.val("Combo") if self.kind == "Shortcut" else "",
                self.val("Playback"), self.steps.get("1.0", "end-1c"))

    def _mark_clean(self):
        self.original = self.draft()
        self._original_action = self._action_snapshot()
        self._sync_save_state(bool(getattr(self, "_has_conflict", False)))
        self._sync_config_bar()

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
            self._mark_clean()

    def new(self):
        if not self.may_leave():
            return
        key = self.val("Button")
        already = [r for r in self.config["rules"] if r[:2] == ["*", key]]
        used = [r[2] for r in already]
        self.load(None)
        self.set("Button", key)
        if key not in WHEEL:
            self.set("Trigger", next((t for t in MODES[:4] if t not in used), "Gesture"))
            self.set("Detail", "U" if self.val("Trigger") == "Gesture" else "")
        if any(r[3] == "switch" for r in already):
            self.action_kind("Preset")
            self.set("Preset", CUSTOM_PRESET_LABEL)
            self.steps.configure(state="normal")
            self.steps.delete("1.0", "end")
            self.steps.insert("1.0", "Pick an action above (or click Search presets).")
            self.steps.configure(state="disabled")
        self.adapt()
        self._mark_clean()

    def discard_draft(self):
        if hasattr(self, "original") and self.draft() == self.original:
            return
        if self.index is not None:
            self.load(self.index)
        else:
            self.load(None)
        self.message.set("Discarded unsaved edits.")

    def _focus_action_editor(self, event=None):
        if self.kind == "Shortcut":
            self.fields["Combo"][1].focus_set()
        elif self.kind == "Preset":
            self.fields["Preset"][1].focus_set()
        elif self.kind == "Custom":
            self.steps.focus_set()

    def _row_menu(self, event):
        iid = self.table.identify_row(event.y)
        if not iid:
            return
        if self.table.selection() != (iid,):
            self.table.selection_set(iid)
            self.selected(None)
        name, _ = self._target_control()
        menu = tk.Menu(self.root, tearoff=0)
        menu.add_command(label=f"Add another trigger for {name}", command=self.new)
        menu.add_command(label="Duplicate binding", command=self.duplicate)
        menu.add_separator()
        menu.add_command(label=f"Reset {name}", command=self.reset_control)
        menu.add_command(label="Delete binding", command=self.delete)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def val(self, name):
        value = self.fields[name][0].get().strip()
        return "Recorded" if name == "Playback" and value == "Keep delays" else value

    def set(self, name, value):
        if name == "Playback" and value == "Recorded":
            value = "Keep delays"
        if name == "Preset":
            values = list(QUICK_PRESETS)
            if value in PRESETS and value not in values:
                values.append(value)
            if tuple(self.fields["Preset"][1]["values"]) != tuple(values):
                self.fields["Preset"][1].configure(values=tuple(values))
        self.fields[name][0].set(value)

    def adapt(self, event=None):
        source = self.val("Source")
        kb = source == "Keyboard"
        mixed = source == "Mixed"
        if event and event.widget == self.fields["Source"][1]:
            self.set("Shortcut", "")
        if kb:
            self.set("Trigger", "Tap")
            self.set("App", "*")
        if hasattr(self, "shortcut_capture_btn"):
            if kb or mixed:
                self.shortcut_capture_btn.pack(side="left", padx=(6, 0))
            else:
                self.shortcut_capture_btn.pack_forget()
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
            if not kb:
                app_name = self.val("App").lower() or "*"
                trig_btn = (self.val("Shortcut").lower().replace(" ", "") + "+" + self.val("Button")
                            if mixed and self.val("Shortcut") else self.val("Button"))
                trig_mode = f"{mode} {self.val('Detail').strip()}" if mode in ("Chord", "Gesture") else mode
                exact = next((i for i, r in enumerate(self.config["rules"])
                              if r[0].lower() == app_name and r[1] == trig_btn and r[2] == trig_mode), None)
                if exact is not None and exact != self.index and self._action_snapshot() == getattr(self, "_original_action", None):
                    self.load(exact)
                    return
                if exact is None and self.index is not None:
                    self.index = None
                    self.table.selection_remove(*self.table.selection())
                    self.title.configure(text=f"Add {mode} · {self.val('Button')}")
        live_hints = {
            "Tap": "Single quick click. Runs on release.",
            "Instant": "Fires immediately on press (cannot share Tap, Double, or Hold).",
            "Double": f"Two quick clicks within {self.config['gap']} ms.",
            "Triple": f"Three quick clicks within {self.config['gap']} ms — separate action from Tap.",
            "Hold": f"Press and hold {self.config['hold']} ms for its own action.",
            "Repeat": f"Starts at {self.config['hold']} ms, repeats every {self.config['rate']} ms while held.",
            "Gesture": f"Hold, move {self.config['step']} px per turn, release.",
            "Chord": "Hold this button, then press a second button.",
        }
        text = ("Global shortcut, e.g. ctrl+shift+j." if kb else live_hints[mode])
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
        if hasattr(self, "timing_link"):
            timing_label = {"Hold": f"Hold: {self.config['hold']} ms · Change…",
                            "Repeat": f"Repeat: {self.config['rate']} ms · Change…",
                            "Double": f"Tap gap: {self.config['gap']} ms · Change…",
                            "Triple": f"Tap gap: {self.config['gap']} ms · Change…",
                            "Gesture": f"Step: {self.config['step']} px · Change…"}.get(mode if not kb and not wheel else "", "")
            if timing_label:
                self.timing_link.configure(text=timing_label)
                self.timing_link.pack(side="right")
            else:
                self.timing_link.pack_forget()
        self.tip = "One action per wheel event." if wheel else text
        self._sync_scope_controls()
        self.preview_clash()

    def refresh_app_choices(self):
        apps = {r[0].lower() for r in (*self.shared["rules"], *self.config["rules"]) if r[0] != "*"}
        if not self.check:
            try:
                apps.update(winio.running_apps())
            except Exception:
                pass
        widget = self.fields["App"][1]
        widget.configure(values=("*", *sorted(apps)))

    def refresh_combo_preview(self):
        combo = self.val("Combo").lower().replace(" ", "")
        text = "Enter a shortcut like alt+c, ctrl+shift+k, or f5 — or click Press keys."
        if combo:
            try:
                parse("keys " + combo)
                text = preset_preview("keys " + combo)
            except ValueError as exc:
                text = str(exc)
        self.steps.configure(state="normal")
        self.steps.delete("1.0", "end")
        self.steps.insert("1.0", text)
        self.steps.edit_reset()
        self.steps.edit_modified(False)
        self.steps.configure(state="disabled")

    def action_kind(self, kind):
        preserved_body = None
        if kind == "Shortcut":
            if self.kind == "Custom":
                body = self.steps.get("1.0", "end-1c").strip()
                if "\n" not in body and body.startswith("keys "):
                    self.set("Combo", body[5:].strip())
            elif self.kind == "Preset" and self.val("Preset") in PRESETS:
                raw = PRESETS[self.val("Preset")]
                if "\n" not in raw and raw.startswith("keys "):
                    self.set("Combo", raw[5:].strip())
        elif kind == "Custom" and self.kind == "Shortcut":
            combo = self.val("Combo").lower().replace(" ", "")
            raw = "keys " + combo if combo else ""
            self.steps.configure(state="normal")
            self.steps.delete("1.0", "end")
            self.steps.insert("1.0", raw)
            self.steps.edit_reset()
            self.steps.edit_modified(False)
        elif kind == "Preset":
            current_raw = ""
            if self.kind == "Shortcut":
                combo = self.val("Combo").lower().replace(" ", "")
                current_raw = "keys " + combo if combo else ""
            elif self.kind in ("Custom", "Recording"):
                current_raw = self.steps.get("1.0", "end-1c").strip()
                self._custom_draft = current_raw
            elif self.val("Preset") in PRESETS:
                current_raw = PRESETS[self.val("Preset")]
            matched = next((k for k, v in PRESETS.items() if v == current_raw), None)
            if matched:
                self.set("Preset", matched)
                self._custom_draft = None
                preserved_body = preset_preview(PRESETS[matched])
            else:
                self.set("Preset", CUSTOM_PRESET_LABEL)
                preserved_body = ("Pick a preset from the dropdown above or click Search presets.\n"
                                  "Your previous steps stay untouched if you switch back.")
        elif kind == "Custom" and self.kind == "Preset":
            if self.val("Preset") in PRESETS:
                preserved_body = PRESETS[self.val("Preset")]
                self._custom_draft = None
            elif getattr(self, "_custom_draft", None) is not None:
                preserved_body = self._custom_draft
                self._custom_draft = None
        if preserved_body is not None:
            self.steps.configure(state="normal")
            self.steps.delete("1.0", "end")
            self.steps.insert("1.0", preserved_body)
            self.steps.edit_reset()
            self.steps.edit_modified(False)
        self.kind = kind
        for name, tab in self.action_tabs.items():
            tab.configure(bg="white" if name == kind else BG, fg=TEAL if name == kind else MUTED)
        for field, show in (("Preset", kind == "Preset"), ("Combo", kind == "Shortcut"),
                            ("Playback", kind in ("Custom", "Recording"))):
            if show:
                self.rows[field].grid(pady=1 if self.compact else 3)
            else:
                self.rows[field].grid_remove()
        if kind == "Shortcut":
            self.refresh_combo_preview()
        editable = kind == "Custom"
        readonly_preview = kind in ("Preset", "Shortcut")
        self.steps.configure(state="normal" if editable else "disabled",
                             font=("Segoe UI" if readonly_preview else "Consolas", -round(14*self.scale)),
                             wrap="word" if readonly_preview else "char",
                             bg="#f1f1fb" if editable else "#f6f7fb")
        self.step_title.configure(text={"Custom":"CUSTOM STEPS", "Preset":"PRESET PREVIEW",
                                        "Shortcut":"SHORTCUT PREVIEW", "Recording":"RECORDED MACRO"}[kind])
        self.action_tool.configure(
            text="Add step…" if editable else "Search presets" if kind=="Preset"
            else "Add more steps…" if kind=="Shortcut" else "Edit steps",
            command=self.add_step if editable else self.templates if kind=="Preset"
            else self._open_custom_steps)
        if editable:
            self.steps.mark_set("insert", "end-1c")
        self.preview_clash()

    def _open_custom_steps(self):
        self.action_kind("Custom")
        self.steps.focus_set()

    def script(self, value):
        self._custom_draft = None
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
        if kind is None and speed == "Recorded" and preset not in PRESETS and "\n" not in value and value.startswith("keys "):
            self.set("Combo", value[5:].strip())
            self.action_kind("Shortcut")
            return
        self.action_kind(kind or ("Preset" if preset in PRESETS and speed == "Recorded" else "Custom"))

    def add_step(self):
        w = dialog(self.root, "Build a custom action")
        label(w,"Add an action step",14,bold=True).pack(anchor="w")
        choices = {"Preset": ("", "Volume up"), "Shortcut": ("keys ", "ctrl+shift+t"),
                   "Focus tab or window": ("focus ", "Meet - | Google Meet"),
                   "Type text": ("text ", "Hello"), "Wait (ms)": ("wait ", "250"),
                   "Mouse click": ("click ", "Middle"), "Open app or URL": ("open ", "calc.exe"),
                   "Brightness change": ("light ", "-10")}
        step = ttk.Combobox(w, values=tuple(choices), state="readonly")
        step.pack(fill="x",pady=8)
        step.current(0)
        value = ttk.Combobox(w, width=42)
        value.pack(fill="x")
        def change(event=None):
            kind_sel = step.get()
            if kind_sel == "Preset":
                options, mode = tuple(PRESETS), "readonly"
            elif kind_sel == "Mouse click":
                options, mode = BUTTONS + WHEEL, "readonly"
            elif kind_sel == "Focus tab or window":
                options, mode = ("Meet - | Google Meet", "YouTube", "Zoom", "Slack", "Microsoft Teams"), "normal"
            else:
                options, mode = (), "normal"
            value.configure(values=options, state=mode)
            value.set(choices[kind_sel][1])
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
            self.steps.delete("1.0", "end")
            self.steps.insert("1.0", text)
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
        app.insert(0, self.val("App") or "*")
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
        if hasattr(self, "reset_item_btn"):
            self._sync_scope_controls()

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
        self._mark_clean()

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
        self._sync_scope_controls()

    def _target_control(self):
        rules = self.config["rules"]
        if self.val("Source") == "Keyboard":
            if self.index is not None and self.index < len(rules) and rules[self.index][1].startswith("Key "):
                return rules[self.index][1][4:], [self.index]
            hotkey = self.val("Shortcut").lower().replace(" ", "")
            hits = [i for i, r in enumerate(rules) if r[1].lower() == "key " + hotkey] if hotkey else []
            return (hotkey or "key"), hits
        btn = self.val("Button")
        hits = [i for i, r in enumerate(rules)
                if not r[1].startswith("Key ") and r[1].split("+")[-1] == btn]
        return btn, hits

    def _meta_allowed(self):
        return (not self.check) or (CUSTOM_LAYOUTS != _DEFAULT_LAYOUTS)

    def _save_meta(self):
        try:
            if (not self.check) or (CUSTOM_LAYOUTS != _DEFAULT_LAYOUTS):
                write_layouts(self.saved_configs)
            if (not self.check) or (ACTIVE_STATE != _DEFAULT_STATE):
                write_active_config(self.active_config)
        except OSError:
            pass

    @staticmethod
    def _clean_profile(cfg):
        return {k: copy.deepcopy(cfg[k]) for k in ("gap", "hold", "step", "rate", "rules")}

    def config_dirty(self):
        snap = self._clean_profile(self.config)
        if self.active_config and self.active_config in self.saved_configs:
            target = self._clean_profile(self.saved_configs[self.active_config])
            if self.scope:
                target = self._clean_profile(mouse_only(target))
            return snap != target
        default_snap = self._clean_profile(DEFAULT)
        return snap != default_snap

    def _sync_config_bar(self):
        if not hasattr(self, "config_picker"):
            return
        entries = {f"★ {cname}": ("saved", cname) for cname in self.saved_configs}
        dirty = self.config_dirty()
        if self.active_config and self.active_config in self.saved_configs:
            current_label = f"★ {self.active_config}"
        elif dirty:
            current_label = "Unsaved setup"
        else:
            current_label = "(No saved configs yet)"
        values = list(entries)
        if current_label not in entries:
            values.insert(0, current_label)
        self.config_entries = entries
        self.config_picker.configure(values=tuple(values))
        self.config_var.set(current_label)
        if not dirty and self.active_config and self.active_config in self.saved_configs:
            self.config_badge.configure(text="✓ Saved", bg="#e8faf5", fg="#067d69")
            self.save_cfg_btn.configure(state="disabled")
        elif dirty:
            self.config_badge.configure(text="● Unsaved", bg="#fff3e7", fg="#98430b")
            self.save_cfg_btn.configure(state="normal")
        else:
            self.config_badge.configure(text="Empty", bg="#f1f2f8", fg=MUTED)
            self.save_cfg_btn.configure(state="disabled")
        next_name = next_config_name(self.saved_configs)
        self.new_cfg_btn.configure(text=f"+ {next_name}")

    def _sync_save_state(self, has_conflict=False):
        if not hasattr(self, "state_badge") or not hasattr(self, "save_button"):
            return
        edited = hasattr(self, "original") and self.draft() != self.original
        if self.index is None:
            self.state_badge.configure(text="● New", bg="#ebe9ff", fg="#4334b0")
            dirty = True
        elif edited:
            self.state_badge.configure(text="● Unsaved", bg="#fff3e7", fg="#98430b")
            dirty = True
        else:
            self.state_badge.configure(text="● Saved", bg="#e8faf5", fg="#067d69")
            dirty = False
        if hasattr(self, "discard_btn"):
            self.discard_btn.configure(state="normal" if edited else "disabled")
        if has_conflict:
            self.save_button.configure(text="Review conflict…", bg=TEAL, fg="white",
                                       activebackground="#d9d6ff", activeforeground=INK)
        elif dirty or not self.active:
            text = "Saved · Enable" if (not dirty and not self.active) else "Save & enable"
            self.save_button.configure(text=text, bg=TEAL, fg="white",
                                       activebackground="#d9d6ff", activeforeground=INK)
        else:
            self.save_button.configure(text="Saved ✓", bg="#e8faf5", fg="#067d69",
                                       activebackground="#d5f5ea", activeforeground="#067d69")

    def _sync_scope_controls(self):
        if hasattr(self, "reset_button") and hasattr(self, "share_all_button"):
            if self.scope:
                self.reset_button.configure(text="Use shared", command=self.inherit,
                                            state="normal" if self.scope in self.profiles else "disabled")
                if self.reset_button.winfo_manager() != "pack":
                    self.reset_button.pack(side="left", padx=(6, 0))
                if self.scope in self.profiles:
                    self.share_all_button.pack(side="left", padx=(6, 0), before=self.reset_button)
                else:
                    self.share_all_button.pack_forget()
            else:
                self.share_all_button.pack_forget()
                self.reset_button.pack_forget()
        if hasattr(self, "reset_item_btn"):
            name, hits = self._target_control()
            short = "key" if self.val("Source") == "Keyboard" or len(name) > 8 else name
            self.reset_item_btn.configure(text=f"Reset {short}", state="normal" if hits else "disabled")
        if hasattr(self, "delete_btn"):
            self.delete_btn.configure(state="normal" if self.index is not None else "disabled")
        if hasattr(self, "copy_btn"):
            self.copy_btn.configure(state="normal" if self.index is not None else "disabled")
        self._sync_config_bar()
        self._sync_save_state(bool(getattr(self, "_has_conflict", False)))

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
                "Use shared bindings?", "Remove this mouse’s custom profile and use shared bindings?",
                parent=self.root):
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
        if self.kind == "Shortcut":
            combo = self.val("Combo").lower().replace(" ", "")
            if not combo:
                raise ValueError("Enter a shortcut such as alt+c or click Press keys.")
            script = "keys " + combo
        elif self.kind == "Preset":
            preset = self.val("Preset")
            if preset not in PRESETS:
                raise ValueError("Choose a preset from the dropdown, or switch to Key combo / Custom steps.")
            script = PRESETS[preset]
        else:
            script = self.steps.get("1.0", "end").strip()
            if script.startswith(("source ", "speed ")):
                raise ValueError("Use the action tabs and Timing menu above to set the source and speed.")
            if self.val("Playback") != "Recorded":
                script = "speed " + self.val("Playback") + "\n" + script
            script = "source " + self.kind + "\n" + script
        return [self.val("App").lower() or "*", btn, mode, script]

    def preview_clash(self, *args):
        if not hasattr(self, "steps") or not hasattr(self, "tip"):
            return
        self._sync_scope_controls()
        if self.kind == "Shortcut":
            self.refresh_combo_preview()
        row = None
        draft_err = None
        try:
            row = self.proposal()
        except ValueError as exc:
            draft_err = exc
        hits = []
        if row is not None:
            try:
                hits = conflicts(self.config["rules"], row, self.index)
            except ValueError as exc:
                draft_err = exc
            if draft_err is None:
                try:
                    if row[1].startswith("Key "):
                        parse_shortcut(row[1][4:])
                    elif row[2].startswith("Chord ") and row[2][6:] == row[1].split("+")[-1]:
                        raise ValueError("Hold button and second button must be different.")
                    parse(row[-1])
                except ValueError as exc:
                    draft_err = exc
        self._has_conflict = bool(hits)
        if hits:
            old = self.config["rules"][hits[0]]
            extra = f" + {len(hits)-1} more" if len(hits)>1 else ""
            self.hint.configure(fg="#98430b", text=f"Already assigned · {title(old[3])[:30]}{extra}")
        elif draft_err is not None:
            is_placeholder = self.kind == "Preset" and self.val("Preset") not in PRESETS
            self.hint.configure(fg=MUTED if is_placeholder else "#98430b", text=str(draft_err))
        else:
            tip = self.tip
            button_name = self.val("Button")
            if self.val("Source") != "Keyboard":
                if self.connected and button_name not in self.controls:
                    tip = f"{button_name} is absent from this map. Choose an available button."
                elif button_name.startswith("Button") and button_name not in self.device.seen:
                    tip = "Unconfirmed input. Press this button to test its signal."
                elif row and row[3] == "keys alt+tab":
                    tip = ("Alt+Tab switches straight to last app (use ctrl+alt+tab to keep overlay).\n"
                           "Hide to tray if you don't want MouseChord in your Alt+Tab list.")
                elif self.index is None and row:
                    existing = [r[2] for r in self.config["rules"]
                                if r[0].lower() == row[0].lower() and r[1] == row[1]]
                    if existing:
                        tip = (f"Active on {button_name}: {', '.join(existing[:4])}.\n"
                               f"Save & enable adds {row[2]} alongside without replacing them.")
            self.hint.configure(fg=MUTED, text=tip.splitlines()[0] if self.compact else tip)
        self._sync_save_state(self._has_conflict)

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
            editing = self.index
            if not hits and editing is not None:
                old_row = data["rules"][editing]
                if old_row[0].lower() == row[0].lower() and old_row[1] == row[1] and old_row[2] != row[2]:
                    editing = None
            data["rules"], i = merge(data["rules"], row, editing, replace=bool(hits))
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
        auto_saved = None
        if self.active_config and self.active_config in self.saved_configs:
            self.saved_configs[self.active_config] = self._clean_profile(self.config)
            self._save_meta()
        elif self.config["rules"]:
            auto_saved = next_config_name(self.saved_configs)
            self.saved_configs[auto_saved] = self._clean_profile(self.config)
            self.active_config = auto_saved
            self._save_meta()
        self.device_list(list(self.connected.values()))
        self.refresh()
        self.load(i)
        self.apply()
        if auto_saved:
            self.message.set(f"Saved binding to “{auto_saved}”.")

    def delete(self):
        if self.index is None:
            return
        app, btn, trigger, script = self.config["rules"][self.index]
        if messagebox.askyesno("Remove binding",
                               f"Remove {btn} · {trigger} in {app if app!='*' else 'all apps'}?\n{title(script)}",
                               parent=self.root):
            data = copy.deepcopy(self.config)
            del data["rules"][self.index]
            try:
                self.commit(data)
            except (ValueError, OSError) as exc:
                messagebox.showerror("Could not remove binding", str(exc))

    def reset_control(self):
        name, hits = self._target_control()
        if not hits:
            self.message.set(f"{name} already uses native Windows behavior.")
            return
        msg = (f"Reset {name} ({len(hits)} binding{'s' if len(hits) != 1 else ''}) "
               f"back to native Windows behavior?")
        if messagebox.askyesno(f"Reset {name}", msg, default="no", parent=self.root):
            data = copy.deepcopy(self.config)
            for idx in reversed(hits):
                del data["rules"][idx]
            try:
                self.commit(data, None)
                self.message.set(f"Reset {name} to native behavior.")
            except (ValueError, OSError) as exc:
                messagebox.showerror("Could not reset control", str(exc), parent=self.root)

    def clear_all(self):
        if not self.config["rules"]:
            self.message.set("No bindings to clear.")
            return
        scope_label = "this mouse profile" if self.scope else "All mice"
        if messagebox.askyesno("Clear bindings", f"Remove all {len(self.config['rules'])} bindings in {scope_label}?",
                               default="no", parent=self.root):
            data = copy.deepcopy(self.config)
            data["rules"] = []
            try:
                self.commit(data, None)
                self.message.set(f"Cleared bindings in {scope_label}.")
            except (ValueError, OSError) as exc:
                messagebox.showerror("Could not clear bindings", str(exc))

    def apply_to_all(self):
        if self.scope not in self.profiles:
            return
        if not self.may_leave():
            return
        if not messagebox.askyesno("Apply custom layout to All mice?",
                                   "Use this mouse's bindings and timing as the shared layout for All mice? "
                                   "Global keyboard shortcuts stay intact.",
                                   parent=self.root):
            return
        global_keys = [r[:] for r in self.shared["rules"] if r[1].startswith("Key ")]
        combined = copy.deepcopy(self.profiles[self.scope])
        combined["rules"] = combined["rules"] + global_keys
        profiles = {k: v for k, v in self.profiles.items() if k != self.scope}
        try:
            write_config(CONFIG, dict(combined, devices=profiles))
            self.shared = combined
            self.profiles = profiles
            self.scope = ""
            self.config = self.shared
            self.device_list(list(self.connected.values()))
            self.refresh()
            self.load(0 if self.config["rules"] else None)
            self.apply()
            self.message.set("Applied mouse layout to All mice.")
        except (ValueError, OSError) as exc:
            messagebox.showerror("Could not apply to All mice", str(exc), parent=self.root)

    def total_reset(self):
        has_timing = any(self.shared[k] != DEFAULT[k] for k in ("gap", "hold", "step", "rate"))
        if not (self.shared["rules"] or self.profiles or has_timing):
            self.message.set("Everything is already at clean empty defaults.")
            return
        if messagebox.askyesno(
                "Total reset",
                "Remove ALL bindings across All mice, delete ALL custom mouse profiles, "
                "and restore default timing?\n\nSaved custom configs in Configs are kept.",
                default="no", parent=self.root):
            try:
                fresh = copy.deepcopy(DEFAULT)
                write_config(CONFIG, dict(fresh, devices={}))
                self.shared = fresh
                self.profiles = {}
                self.scope = ""
                self.config = self.shared
                self.active_config = None
                self._save_meta()
                self.device_list(list(self.connected.values()))
                self.refresh()
                self.load(None)
                self.apply()
                self.message.set("Total reset complete. All mice and timing restored to clean defaults.")
            except (ValueError, OSError) as exc:
                messagebox.showerror("Could not reset settings", str(exc), parent=self.root)

    def reset_dialog(self):
        if not self.may_leave():
            return
        w = dialog(self.root, "Reset bindings & profiles")
        label(w, "Choose what to reset", 15, bold=True).pack(anchor="w")
        label(w, "Reset a single button/shortcut, clear the current profile, or restore clean defaults.",
              color=MUTED).pack(anchor="w", pady=(3, 12))
        name, control_hits = self._target_control()
        scope_label = (self.connected[self.scope].caption if self.scope in self.connected
                       else "this mouse" if self.scope else "All mice")
        has_any = bool(self.shared["rules"] or self.profiles or
                       any(self.shared[k] != DEFAULT[k] for k in ("gap", "hold", "step", "rate")))

        def add_option(caption, detail, command, enabled, danger=False):
            row = box(w, BG, padx=12, pady=10)
            row.pack(fill="x", pady=4)
            btn = button(row, caption, lambda: (w.destroy(), command()), accent=danger)
            btn.configure(state="normal" if enabled else "disabled", width=24)
            btn.pack(side="right", padx=(10, 0))
            info = box(row, BG)
            info.pack(side="left", fill="both", expand=True)
            label(info, caption, 10, bold=True).pack(anchor="w")
            label(info, detail, 9, MUTED).pack(anchor="w")

        sel_rule = self.config["rules"][self.index] if self.index is not None else None
        add_option("Reset selected binding",
                   f"{sel_rule[1].removeprefix('Key ')} · {sel_rule[2]} → {title(sel_rule[3])}" if sel_rule
                   else "No saved binding row selected.",
                   self.delete, sel_rule is not None)
        add_option(f"Reset {name}",
                   f"Clears {len(control_hits)} binding(s) on {name} only.",
                   self.reset_control, bool(control_hits))
        add_option("Clear current profile",
                   f"Clears {len(self.config['rules'])} binding(s) in {scope_label} (keeps timing).",
                   self.clear_all, bool(self.config["rules"]))
        if self.scope in self.profiles:
            add_option("Use shared profile",
                       "Removes this mouse's custom override and inherits All mice.",
                       self.inherit, True)
        add_option("Total reset (everything)",
                   "Clears All mice, custom mouse profiles, and resets timing to defaults.",
                   self.total_reset, has_any, danger=has_any)
        w.bind("<Escape>", lambda e: w.destroy())

    def _prepare_config_save(self):
        if hasattr(self, "original") and self.draft() != self.original:
            ans = messagebox.askyesnocancel(
                "Unsaved binding edits",
                "Include your current unsaved binding edits in this config?",
                parent=self.root,
            )
            if ans is None:
                return False
            if ans:
                before_snapshot = copy.deepcopy(self.config["rules"])
                self.save()
                if self.config["rules"] == before_snapshot and self.draft() != self.original:
                    return False
        return True

    def _confirm_save_before_load(self):
        if not self.may_leave():
            return False
        if not self.config_dirty():
            return True
        current_label = self.active_config or next_config_name(self.saved_configs)
        w = dialog(self.root, "Unsaved config changes")
        label(w, "Save current configuration before loading?", 14, bold=True).pack(anchor="w")
        msg = (f"Your active setup differs from “{self.active_config}”."
               if self.active_config in self.saved_configs
               else f"Your current setup isn't saved in a custom config yet.")
        label(w, msg, color=MUTED, wraplength=380, justify="left").pack(anchor="w", pady=(6, 14))
        choice = ["cancel"]
        def pick(val):
            choice[0] = val
            w.destroy()
        bar = box(w)
        bar.pack(fill="x")
        button(bar, "Cancel", lambda: pick("cancel")).pack(side="left")
        button(bar, "Discard & load", lambda: pick("discard")).pack(side="left", padx=8)
        button(bar, f"Save to {current_label} & load", lambda: pick("save"), True).pack(side="right")
        w.bind("<Escape>", lambda e: pick("cancel"))
        self.root.wait_window(w)
        if choice[0] == "cancel":
            return False
        if choice[0] == "save":
            self.saved_configs[current_label] = self._clean_profile(self.config)
            self.active_config = current_label
            self._save_meta()
        return True

    def _apply_config_payload(self, kind, cfg_name, payload, to_all=True):
        config = copy.deepcopy(payload)
        if to_all:
            profiles = {k: v for k, v in self.profiles.items() if k != self.scope} if self.scope else self.profiles
            write_config(CONFIG, dict(config, devices=profiles))
            self.shared = config
            self.profiles = profiles
            self.scope = ""
            self.config = self.shared
            self.active_config = cfg_name if kind == "saved" else None
            self._save_meta()
            self.device_list(list(self.connected.values()))
            self.refresh()
            self.load(0 if self.config["rules"] else None)
            self.apply()
        else:
            config = mouse_only(config)
            if payload["rules"] and not config["rules"]:
                raise ValueError("Choose Load config for All mice for keyboard-only configs.")
            self.active_config = None
            self._save_meta()
            self.commit(config, 0 if config["rules"] else None)
        self.message.set(f"Loaded “{cfg_name}”.")

    def _on_pick_config(self, event=None):
        selected = self.config_var.get()
        entry = self.config_entries.get(selected)
        if not entry:
            self._sync_config_bar()
            return
        kind, cfg_name = entry
        if kind == "saved" and cfg_name == self.active_config and not self.config_dirty():
            return
        if not self._confirm_save_before_load():
            self._sync_config_bar()
            return
        try:
            payload = self.saved_configs[cfg_name]
            self._apply_config_payload(kind, cfg_name, payload, to_all=(not self.scope))
        except (ValueError, OSError) as exc:
            messagebox.showerror("Could not load config", str(exc), parent=self.root)
            self._sync_config_bar()

    def save_active_config(self):
        if not self._prepare_config_save():
            return
        if self.active_config and self.active_config in self.saved_configs:
            self.saved_configs[self.active_config] = self._clean_profile(self.config)
            self._save_meta()
            self._sync_scope_controls()
            self.message.set(f"Updated config “{self.active_config}”.")
        else:
            self.save_as_new_config()

    def save_as_new_config(self):
        if not self._prepare_config_save():
            return
        default_name = next_config_name(self.saved_configs)
        w = dialog(self.root, "Save custom configuration")
        label(w, "Save all current buttons & timing", 14, bold=True).pack(anchor="w")
        label(w, f"Includes {len(self.config['rules'])} binding(s) and your timing preferences.",
              color=MUTED).pack(anchor="w", pady=(3, 10))
        name_var = tk.StringVar(value=default_name)
        entry = ttk.Entry(w, textvariable=name_var, width=32)
        entry.pack(fill="x", pady=(0, 12))
        entry.select_range(0, "end")
        entry.focus_set()
        def confirm(event=None):
            raw_name = name_var.get().strip()
            if not raw_name or len(raw_name) > 60:
                messagebox.showerror("Check config name", "Enter a name between 1 and 60 characters.", parent=w)
                return
            if raw_name in self.saved_configs and not messagebox.askyesno(
                    "Overwrite config?", f"Replace saved config “{raw_name}”?", parent=w):
                return
            try:
                snapshot = self._clean_profile(self.config)
                self.saved_configs[raw_name] = snapshot
                self.active_config = raw_name
                self._save_meta()
                w.destroy()
                self._sync_scope_controls()
                self.message.set(f"Saved custom config “{raw_name}”.")
            except (ValueError, OSError) as exc:
                messagebox.showerror("Could not save config", str(exc), parent=w)
        bar = box(w)
        bar.pack(fill="x")
        button(bar, "Cancel", w.destroy).pack(side="left")
        button(bar, "Save config", confirm, True).pack(side="right")
        w.bind("<Return>", confirm)
        w.bind("<Escape>", lambda e: w.destroy())

    def _format_config_preview(self, cfg_name, cfg):
        lines = [f"{cfg_name}  ·  Hold {cfg['hold']} ms  ·  Gap {cfg['gap']} ms  ·  Repeat {cfg['rate']} ms  ·  Step {cfg['step']} px", ""]
        by_btn = {}
        key_rules = []
        for app, btn, trigger, action in cfg["rules"]:
            action_label = next((k for k, v in PRESETS.items() if v == action), title(action))
            app_note = "" if app == "*" else f" [{app}]"
            if btn.startswith("Key "):
                key_rules.append(f"{btn[4:]} → {action_label}{app_note}")
            else:
                base = btn.split("+")[-1]
                mod = "" if "+" not in btn else btn.rsplit("+", 1)[0] + "+"
                by_btn.setdefault(base, []).append(f"{mod}{trigger}: {action_label}{app_note}")
        if by_btn or key_rules:
            lines.append("Changed:")
            for btn, items in by_btn.items():
                lines.append(f"  • {btn}:  " + "  |  ".join(items))
            if key_rules:
                lines.append("  • Keys:  " + "  |  ".join(key_rules))
        else:
            lines.append("Changed: none")
        base_controls = list(dict.fromkeys((*BUTTONS, *WHEEL, *self.controls)))
        normal = [c for c in base_controls if c not in by_btn]
        lines.append("")
        lines.append("Normal (default): " + (", ".join(normal) if normal else "none"))
        return "\n".join(lines)

    def layouts(self, save_mode=False):
        if not self.may_leave():
            return
        w = dialog(self.root, "Configs — your custom configurations")
        headline = box(w)
        headline.pack(fill="x")
        label(headline, "Custom configurations", 15, bold=True).pack(side="left")
        state_text = (f"Active: {self.active_config} · {'Unsaved edits' if self.config_dirty() else 'Saved ✓'}"
                      if self.active_config in self.saved_configs
                      else ("Active: Unsaved setup" if self.config_dirty() else "Active: Empty"))
        label(headline, state_text, 9, "#98430b" if self.config_dirty() else "#067d69", True).pack(side="right")
        label(w, "Save, switch, or rename your custom mouse configs. Only changed buttons are remapped.",
              color=MUTED).pack(anchor="w", pady=(3, 10))
        if self._meta_allowed():
            try:
                self.saved_configs = read_layouts()
            except Exception:
                pass
        saved = self.saved_configs
        entries = []

        save_row = box(w, BG, padx=10, pady=8)
        save_row.pack(fill="x", pady=(0, 10))
        label(save_row, "Save current as:", 10, bold=True).pack(side="left")
        new_name = tk.StringVar(value=next_config_name(saved))
        name_box = ttk.Entry(save_row, textvariable=new_name, width=20)
        name_box.pack(side="left", fill="x", expand=True, padx=8)

        body_pane = box(w)
        body_pane.pack(fill="both", expand=True)
        body_pane.columnconfigure(0, weight=2)
        body_pane.columnconfigure(1, weight=3)

        left_col = box(body_pane)
        left_col.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        label(left_col, "SAVED CONFIGS", 9, MUTED, True).pack(anchor="w", pady=(0, 4))
        list_wrap = box(left_col)
        list_wrap.pack(fill="both", expand=True)
        items = tk.Listbox(list_wrap, width=28, height=11, relief="flat", bg=BG, fg=INK,
                           selectbackground=TEAL, exportselection=False, font=("Segoe UI", 10))
        lscroll = ttk.Scrollbar(list_wrap, command=items.yview)
        lscroll.pack(side="right", fill="y")
        items.configure(yscrollcommand=lscroll.set)
        items.pack(side="left", fill="both", expand=True)

        list_actions = box(left_col)
        list_actions.pack(fill="x", pady=(6, 0))
        rename_btn = button(list_actions, "Rename", None)
        rename_btn.configure(padx=8, pady=4)
        rename_btn.pack(side="left")
        del_btn = button(list_actions, "Delete", None, flat=True)
        del_btn.configure(padx=8, pady=4)
        del_btn.pack(side="left", padx=(6, 0))

        right_col = box(body_pane)
        right_col.grid(row=0, column=1, sticky="nsew")
        label(right_col, "BUTTON STATUS PREVIEW", 9, MUTED, True).pack(anchor="w", pady=(0, 4))
        preview = tk.Text(right_col, width=42, height=12, font=("Segoe UI", 10), bg=BG, fg=INK,
                          relief="flat", wrap="word", padx=12, pady=10)
        preview.pack(fill="both", expand=True)
        load_all_btn = None
        load_one_btn = None

        def rebuild_list(select_name=None):
            nonlocal entries
            entries = []
            items.delete(0, "end")
            for custom_name, cfg in saved.items():
                mark = " (active)" if custom_name == self.active_config else ""
                entries.append(("saved", custom_name, cfg))
                items.insert("end", f"★ {custom_name} · {len(cfg['rules'])}{mark}")
            idx = 0
            if select_name:
                idx = next((i for i, e in enumerate(entries) if e[1] == select_name), 0)
            elif self.active_config:
                idx = next((i for i, e in enumerate(entries) if e[0] == "saved" and e[1] == self.active_config), 0)
            if entries:
                items.selection_set(idx)
                items.see(idx)
            show()

        def current_entry():
            if not entries:
                return None
            sel = items.curselection()
            pos = sel[0] if sel else 0
            return entries[pos]

        def show(event=None):
            entry = current_entry()
            has_entry = entry is not None
            del_btn.configure(state="normal" if has_entry else "disabled")
            rename_btn.configure(state="normal" if has_entry else "disabled")
            if load_all_btn:
                load_all_btn.configure(state="normal" if has_entry else "disabled")
            if load_one_btn:
                load_one_btn.configure(state="normal" if has_entry else "disabled")
            preview.configure(state="normal")
            preview.delete("1.0", "end")
            if not has_entry:
                preview.insert("1.0", "No saved configs yet.\n\nClick Save new config above (or Save & enable in the editor) to create Config 1.")
            else:
                _, raw_name, cfg = entry
                preview.insert("1.0", self._format_config_preview(raw_name, cfg))
            preview.configure(state="disabled")

        def save_current():
            raw_name = new_name.get().strip()
            if not raw_name or len(raw_name) > 60:
                messagebox.showerror("Enter config name", "Type a name (1–60 characters).", parent=w)
                name_box.focus_set()
                return
            snapshot = self._clean_profile(self.config)
            if raw_name in saved and not messagebox.askyesno(
                    "Overwrite config?", f"Replace saved config “{raw_name}”?", parent=w):
                return
            try:
                saved[raw_name] = snapshot
                self.active_config = raw_name
                self._save_meta()
                new_name.set(next_config_name(saved))
                rebuild_list(raw_name)
                self._sync_scope_controls()
                self.message.set(f"Saved config “{raw_name}”.")
            except (ValueError, OSError) as exc:
                messagebox.showerror("Could not save config", str(exc), parent=w)

        def rename_saved():
            kind, raw_name, cfg = current_entry()
            if kind != "saved":
                return
            rw = dialog(w, "Rename configuration")
            label(rw, f"Rename “{raw_name}”", 13, bold=True).pack(anchor="w", pady=(0, 8))
            nv = tk.StringVar(value=raw_name)
            nb = ttk.Entry(rw, textvariable=nv, width=30)
            nb.pack(fill="x", pady=(0, 10))
            nb.select_range(0, "end")
            nb.focus_set()
            def done_rename(e=None):
                target = nv.get().strip()
                if not target or len(target) > 60:
                    messagebox.showerror("Invalid name", "Enter 1–60 characters.", parent=rw)
                    return
                if target != raw_name and target in saved:
                    messagebox.showerror("Name exists", f"“{target}” already exists.", parent=rw)
                    return
                updated = {(target if k == raw_name else k): v for k, v in saved.items()}
                saved.clear()
                saved.update(updated)
                if self.active_config == raw_name:
                    self.active_config = target
                self._save_meta()
                rw.destroy()
                rebuild_list(target)
                self._sync_scope_controls()
            bar_r = box(rw)
            bar_r.pack(fill="x")
            button(bar_r, "Cancel", rw.destroy).pack(side="left")
            button(bar_r, "Rename", done_rename, True).pack(side="right")
            rw.bind("<Return>", done_rename)
            rw.bind("<Escape>", lambda e: rw.destroy())

        def delete_saved():
            kind, raw_name, _ = current_entry()
            if kind != "saved":
                return
            if messagebox.askyesno("Delete saved config", f"Delete custom config “{raw_name}”?", parent=w):
                try:
                    del saved[raw_name]
                    if self.active_config == raw_name:
                        self.active_config = None
                    self._save_meta()
                    new_name.set(next_config_name(saved))
                    rebuild_list()
                    self._sync_scope_controls()
                except (ValueError, OSError) as exc:
                    messagebox.showerror("Could not delete config", str(exc), parent=w)

        def apply_layout(to_all, event=None):
            entry = current_entry()
            if not entry:
                return
            kind, raw_name, chosen_cfg = entry
            if kind == "saved" and raw_name == self.active_config and not self.config_dirty() and (to_all == (not self.scope)):
                w.destroy()
                return
            w.grab_release()
            ok = self._confirm_save_before_load()
            if not ok:
                if w.winfo_exists():
                    w.grab_set()
                return
            try:
                self._apply_config_payload(kind, raw_name, chosen_cfg, to_all=to_all)
                w.destroy()
            except (ValueError, OSError) as exc:
                messagebox.showerror("Could not load config", str(exc), parent=self.root)
                if w.winfo_exists():
                    w.grab_set()

        def new_blank_config():
            bname = next_config_name(saved)
            try:
                saved[bname] = copy.deepcopy(DEFAULT)
                self._save_meta()
                new_name.set(next_config_name(saved))
                rebuild_list(bname)
                self._sync_scope_controls()
            except (ValueError, OSError) as exc:
                messagebox.showerror("Could not create blank config", str(exc), parent=w)

        button(save_row, "Save new config", save_current, True).pack(side="left")
        new_blank = button(save_row, "+ Blank", new_blank_config)
        new_blank.configure(padx=8, pady=5)
        new_blank.pack(side="left", padx=(6, 0))
        rename_btn.configure(command=rename_saved)
        del_btn.configure(command=delete_saved)
        items.bind("<<ListboxSelect>>", show)
        items.bind("<Double-Button-1>", lambda e: apply_layout(not self.scope))
        items.bind("<Delete>", lambda e: delete_saved())
        items.bind("<F2>", lambda e: rename_saved())
        bar = box(w)
        bar.pack(fill="x", pady=(10, 0))
        if self.scope:
            load_one_btn = button(bar, "Load to this mouse", lambda: apply_layout(False))
            load_one_btn.pack(side="left")
        load_all_btn = button(bar, "Load config (All mice & keys)", lambda: apply_layout(True), True)
        load_all_btn.pack(side="right")
        rebuild_list()
        w.bind("<Escape>", lambda e: w.destroy())
        if save_mode:
            name_box.select_range(0, "end")
            name_box.focus_set()

    configs = layouts

    def type_preset(self, event):
        if event.char and event.char.isalnum() and not (event.state & 0x20004):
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

    def _capture_keys(self, accept, modifiers_only=False):
        resume = self.active
        self.request(None)
        window = capture_shortcut(self.root, accept, modifiers_only=modifiers_only)
        def restore(e):
            if e.widget == window and not self.closed:
                if self.root.state() == "normal":
                    self.root.lift()
                    self.root.focus_force()
                if resume:
                    self.apply()
        window.bind("<Destroy>", restore, add="+")

    def capture_trigger(self):
        mixed = self.val("Source") == "Mixed"
        def accept(combo):
            self.set("Shortcut", combo)
            self.adapt()
        self._capture_keys(accept, modifiers_only=mixed)

    def capture_combo(self):
        def accept(combo):
            self.set("Combo", combo)
            self.action_kind("Shortcut")
        self._capture_keys(accept)

    def recorder(self):
        if getattr(self, "_rec_window", None) and self._rec_window.winfo_exists():
            self._rec_window.lift()
            return
        resume = self.active
        self.request(None)
        window = record(self.root, lambda value: self.script("source Recording\n"+value))
        self._rec_window = window
        def restore(e):
            if e.widget == window:
                self._rec_window = None
                if not self.closed:
                    if self.root.state() == "normal":
                        self.root.lift()
                        self.root.focus_force()
                    if resume:
                        self.apply()
        window.bind("<Destroy>", restore, add="+")

    def timing(self):
        if not self.may_leave():
            return
        w = dialog(self.root, "Timing and sensitivity")
        label(w, "Customize hold & tap durations", 14, bold=True).pack(anchor="w")
        label(w, "Lower Hold carefully (200–350 ms stays reliable while normal clicks stay taps).",
              color=MUTED).pack(anchor="w", pady=(3, 10))
        presets_bar = box(w)
        presets_bar.pack(fill="x", pady=(0, 8))
        label(presets_bar, "Quick feel:", 10, MUTED, True).pack(side="left", padx=(0, 8))
        entries = {}
        limits = {"hold": (150, 3000, 20), "gap": (100, 900, 20),
                  "rate": (60, 2000, 20), "step": (12, 300, 4)}
        specs = (
            ("hold", "Hold press (ms)", "Minimum press duration to count as Hold (150–3000 ms)"),
            ("gap", "Double / Triple window (ms)", "Max gap between multi-clicks (100–900 ms)"),
            ("rate", "Repeat interval (ms)", "Delay between repeated triggers while held (60–2000 ms)"),
            ("step", "Gesture distance (px)", "Pixels per movement direction step (12–300 px)"),
        )
        warn = tk.StringVar()

        def check_hold(*_):
            try:
                val = int(entries["hold"].get())
                warn.set("Heads up: under 200 ms may mistake normal clicks for a Hold." if val < 200 else "")
            except ValueError:
                warn.set("")

        def apply_preset(vals):
            for k, v in vals.items():
                entries[k].set(str(v))

        for label_text, vals in (
            ("Snappy (280 ms)", {"gap": 220, "hold": 280, "rate": 100, "step": 36}),
            ("Standard (480 ms)", {"gap": 260, "hold": 480, "rate": 140, "step": 48}),
            ("Relaxed (700 ms)", {"gap": 340, "hold": 700, "rate": 180, "step": 64}),
        ):
            btn = button(presets_bar, label_text, lambda v=vals: apply_preset(v))
            btn.configure(padx=8, pady=4)
            btn.pack(side="left", padx=(0, 6))

        for key, heading, detail in specs:
            lo, hi, inc = limits[key]
            row = box(w, BG, padx=10, pady=8)
            row.pack(fill="x", pady=3)
            info = box(row, BG)
            info.pack(side="left", fill="x", expand=True)
            label(info, heading, 10, bold=True).pack(anchor="w")
            label(info, detail, 9, MUTED).pack(anchor="w")
            var = tk.StringVar(value=str(self.config[key]))
            entries[key] = var
            if key == "hold":
                var.trace_add("write", check_hold)
            ctrl = box(row, BG)
            ctrl.pack(side="right", padx=(10, 0))
            def step_val(k=key, delta=inc, low=lo, high=hi):
                try:
                    cur = int(entries[k].get())
                except ValueError:
                    cur = self.config[k]
                entries[k].set(str(max(low, min(high, cur + delta))))
            minus_btn = button(ctrl, "−", lambda k=key, d=-inc, l=lo, h=hi: step_val(k, d, l, h))
            minus_btn.configure(padx=7, pady=2)
            minus_btn.pack(side="left")
            ttk.Entry(ctrl, textvariable=var, width=6, justify="center").pack(side="left", padx=4)
            plus_btn = button(ctrl, "+", lambda k=key, d=inc, l=lo, h=hi: step_val(k, d, l, h))
            plus_btn.configure(padx=7, pady=2)
            plus_btn.pack(side="left")

        label(w, "", 9, "#98430b", True, textvariable=warn, anchor="w").pack(fill="x", pady=(6, 0))
        check_hold()

        def save_timing():
            try:
                data = dict(self.config, **{k: int(v.get()) for k, v in entries.items()})
                self.commit(data, self.index)
                w.destroy()
            except Exception as exc:
                messagebox.showerror("Check timing", str(exc), parent=w)

        bar = box(w)
        bar.pack(fill="x", pady=(10, 0))
        button(bar, "Cancel", w.destroy).pack(side="left")
        button(bar, "Save & apply timing", save_timing, True).pack(side="right")
        w.bind("<Return>", lambda e: save_timing())
        w.bind("<Escape>", lambda e: w.destroy())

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
                 "Ctrl+K presets · Ctrl+F find · Ctrl+N new · Ctrl+S save & enable.\n"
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
            ("focus Meet - | Google Meet", "Jump to a matching browser tab or window"),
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
        elif cmd == "resume":
            if self.service:
                self.service.scan()
                if self.active:
                    self.apply()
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
                    self._sync_save_state(bool(getattr(self, "_has_conflict", False)))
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
