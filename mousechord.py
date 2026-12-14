"""MouseChord for Windows. Run with python mousechord.py."""
import copy
import json
import os
from pathlib import Path
import queue
import sys
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

from engine import (BUTTONS, DEFAULT, MODES, MODS, SPEEDS, WHEEL,
                    compile_rules, parse)
import winio
from recorder import record
from templates import ACTIONS as PRESETS, GROUPS, LAYOUTS

HOME = Path(os.environ["LOCALAPPDATA"]) / "MouseChord"
CONFIG = HOME / "bindings.json"
INK, MUTED, TEAL, BG = "#13283d", "#50677a", "#007565", "#edf2f6"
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
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def label(parent, text, size=10, color=INK, bold=False, **kwargs):
    return tk.Label(parent, text=text, font=("Segoe UI", size, "bold" if bold else "normal"),
                    bg=parent["bg"], fg=color, **kwargs)


def box(parent, bg="white", **kwargs):
    return tk.Frame(parent, bg=bg, **kwargs)


def button(parent, text, command, accent=False):
    return tk.Button(parent, text=text, command=command, relief="flat", bd=0,
                     font=("Segoe UI", 10, "bold"), padx=12, pady=6, cursor="hand2",
                     bg=TEAL if accent else "#e4edf2", fg="white" if accent else INK,
                     activebackground="#bde8dd", activeforeground=INK)


def dialog(root, title):
    w = tk.Toplevel(root, bg="white", padx=22, pady=18)
    w.title(title)
    w.transient(root)
    w.resizable(False, False)
    w.grab_set()
    return w


class Editor:
    def __init__(self, root, check=False):
        self.root, self.index, self.active = root, None, False
        self.config = copy.deepcopy(DEFAULT)
        self.service = None
        self.message = tk.StringVar(value="Starting…")
        root.title("MouseChord  •  Windows")
        root.configure(bg=BG)
        root.option_add("*Font", "{Segoe UI} 10")
        root.geometry("1080x750")
        root.minsize(965, 660)
        root.protocol("WM_DELETE_WINDOW", self.exit)
        error = None
        if not check and CONFIG.exists():
            try:
                self.config = read_config(CONFIG)
            except Exception as exc:
                error = f"Could not load bindings. Defaults are paused. {exc}"
        self.header()
        self.body()
        self.refresh()
        self.load(0 if self.config["rules"] else None)
        if not check:
            self.service = winio.Runtime()
            self.poll()
            if error:
                self.message.set(error)
            else:
                self.apply()

    def header(self):
        top = box(self.root, INK, padx=20, pady=13)
        top.pack(fill="x")
        label(top, "MouseChord", 17, "white", True).pack(side="left")
        label(top, "   /   Ctrl + Alt + F8 to pause", 10, "#afc7d7").pack(side="left")
        self.toggle = button(top, "Enable", self.pause, True)
        self.toggle.pack(side="right")
        self.badge = label(top, "PAUSED", 10, "#97edcd", True)
        self.badge.pack(side="right", padx=16)
        bar = box(self.root, BG, padx=20, pady=10)
        bar.pack(fill="x")
        label(bar, "Bindings", 15, bold=True).pack(side="left")
        for name, fn in (("Help", self.help), ("Timing", self.timing), ("Export", self.export),
                         ("Import", self.import_file), ("Layouts", self.layouts)):
            button(bar, name, fn).pack(side="right", padx=3)
        foot = box(self.root, BG, padx=20, pady=10)
        foot.pack(side="bottom", fill="x")
        label(foot, "", textvariable=self.message, color=MUTED, anchor="w").pack(fill="x")

    def body(self):
        area = box(self.root, BG, padx=18)
        area.pack(fill="both", expand=True)
        left = box(area, padx=14, pady=14)
        right = box(area, padx=16, pady=12)
        right.pack(side="right", fill="y", padx=(12, 0))
        left.pack(side="left", fill="both", expand=True)
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("Treeview", rowheight=36, font=("Segoe UI", 10), foreground=INK,
                        borderwidth=0, background="white", fieldbackground="white")
        style.map("Treeview", background=[("selected", "#ceeee7")], foreground=[("selected", INK)])
        style.configure("Treeview.Heading", background=BG, foreground=MUTED,
                        font=("Segoe UI", 9, "bold"), relief="flat", padding=6)
        row = box(left)
        row.pack(fill="x", pady=(0, 12))
        button(row, "+ New", lambda: self.load(None), True).pack(side="left")
        button(row, "Duplicate", self.duplicate).pack(side="left", padx=5)
        button(row, "Delete", self.delete).pack(side="right")
        label(left, "Minimize to keep running. Close to turn off.", color=MUTED).pack(
            side="bottom", anchor="w", pady=(10, 0))
        grid = box(left)
        grid.pack(fill="both", expand=True)
        self.table = ttk.Treeview(grid, columns=("Input", "Trigger", "Action", "App"),
                                  show="headings", selectmode="browse", height=8)
        for name, width in zip(self.table["columns"], (115, 130, 155, 80)):
            self.table.column(name, width=width, minwidth=58, anchor="w")
            self.table.heading(name, text=name.upper(), anchor="w")
        scroll = ttk.Scrollbar(grid, command=self.table.yview)
        scroll.pack(side="right", fill="y")
        self.table.configure(yscrollcommand=scroll.set)
        self.table.pack(fill="both", expand=True)
        self.table.bind("<<TreeviewSelect>>", self.selected)

        self.title = label(right, "Edit binding", 14, bold=True)
        self.title.pack(anchor="w")
        self.fields = {}
        for name, options in (("Source", KINDS), ("Button", BUTTONS+WHEEL),
                              ("Shortcut", None), ("Trigger", MODES),
                              ("Detail", ()), ("App", None), ("Preset", tuple(PRESETS)),
                              ("Playback", tuple(SPEEDS))):
            row = box(right)
            row.pack(fill="x", pady=3)
            caption = label(row, name, anchor="w", width=10, color=MUTED)
            caption.pack(side="left")
            var = tk.StringVar()
            if options is None:
                widget = ttk.Entry(row, textvariable=var, width=26)
            else:
                widget = ttk.Combobox(row, values=options, textvariable=var,
                                      state="readonly", width=24)
            widget.pack(side="right", fill="x", expand=True)
            self.fields[name] = (var, widget, caption)
            if name in ("Source", "Trigger"):
                widget.bind("<<ComboboxSelected>>", self.adapt)
            if name == "Preset":
                widget.bind("<<ComboboxSelected>>", lambda e: self.script(PRESETS[self.val("Preset")]))
        self.hint = label(right, "", color=MUTED, anchor="w", justify="left", wraplength=338)
        self.hint.pack(fill="x", pady=5)
        row = box(right)
        row.pack(fill="x", pady=(0, 5))
        button(row, "Browse templates", self.templates).pack(side="left")
        button(row, "Record macro", self.recorder).pack(side="right")
        button(right, "Save & enable", self.save, True).pack(side="bottom", fill="x", pady=(10, 0))
        self.steps = tk.Text(right, width=39, height=5, font=("Consolas", 10), bg="#f3f7fa",
                             fg=INK, relief="flat", padx=8, pady=8, undo=True, wrap="none")
        self.steps.pack(fill="both", expand=True)

    def val(self, name):
        return self.fields[name][0].get().strip()

    def set(self, name, value):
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
        mode = self.val("Trigger")
        for key, enabled, state in (("Button", not kb, "readonly"),
                                    ("Trigger", not kb, "readonly"),
                                    ("Shortcut", kb or mixed, "normal"),
                                    ("App", not kb, "normal")):
            self.fields[key][1].configure(state=state if enabled else "disabled")
        self.fields["Shortcut"][2].configure(text="Modifiers" if mixed else "Shortcut")
        self.fields["Detail"][2].configure(text={"Chord": "Then", "Gesture": "Path"}.get(mode, "Detail"))
        detail = self.fields["Detail"][1]
        detail.configure(values=BUTTONS+WHEEL if mode == "Chord" else ("U", "D", "L", "R", "UR", "DL"),
                         state="readonly" if mode == "Chord" else "normal" if mode == "Gesture" else "disabled")
        if event and event.widget == self.fields["Trigger"][1]:
            self.set("Detail", {"Chord": "WheelUp", "Gesture": "U"}.get(mode, ""))
        text = ("Global shortcut, e.g. ctrl+shift+j." if kb else HINTS[mode])
        text += ("\nModifiers: ctrl, shift, alt, win. Join with +." if mixed else
                 "\nApp: * for all, or a name like chrome.exe." if not kb else
                 "\nRelease modifiers for shortcut playback.")
        self.hint.configure(text=text)

    def script(self, value):
        speed = "Recorded"
        if value.startswith("speed "):
            first, _, value = value.partition("\n")
            speed = first[6:]
        self.set("Playback", speed)
        self.steps.delete("1.0", "end")
        self.steps.insert("1.0", value)
        self.set("Preset", next((k for k, v in PRESETS.items() if v == value), "Custom"))

    def refresh(self):
        self.table.delete(*self.table.get_children())
        for i, (app, btn, mode, value) in enumerate(self.config["rules"]):
            name = next((k for k, v in PRESETS.items() if v == value), None)
            if not name:
                name = value.splitlines()[0] if "\n" not in value else f"Macro • {len(value.splitlines())} steps"
            self.table.insert("", "end", iid=str(i), values=(btn.removeprefix("Key "), mode,
                              name, "All" if app == "*" else app))

    def selected(self, event):
        rows = self.table.selection()
        if rows and self.index != int(rows[0]):
            self.load(int(rows[0]))

    def load(self, i):
        self.index = i
        self.title.configure(text="New binding" if i is None else "Edit binding")
        if i is None:
            self.table.selection_remove(*self.table.selection())
            app, btn, mode, value = "*", "Middle", "Tap", "switch"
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

    def duplicate(self):
        if self.index is not None:
            self.index = None
            self.table.selection_remove(*self.table.selection())
            self.title.configure(text="New binding")

    def save(self):
        try:
            source, btn = self.val("Source"), self.val("Button")
            shortcut = self.val("Shortcut").lower()
            if source == "Keyboard":
                btn = "Key " + shortcut
            elif source == "Mixed":
                parts = shortcut.split("+")
                if not all(p in MODS for p in parts) or len(set(parts)) != len(parts):
                    raise ValueError("Use modifiers such as ctrl+shift")
                btn = "+".join([m for m in MODS if m in parts]+[btn])
            mode = self.val("Trigger")
            if mode == "Chord":
                mode += " " + self.val("Detail")
            elif mode == "Gesture":
                mode += " " + self.val("Detail").upper().replace(" ", "")
            script = self.steps.get("1.0", "end").strip()
            if self.val("Playback") != "Recorded":
                script = "speed " + self.val("Playback") + "\n" + script
            parse(script)
            row = [self.val("App").lower() or "*", btn, mode, script]
            data = copy.deepcopy(self.config)
            i = self.index
            if i is None:
                i = len(data["rules"])
                data["rules"].append(row)
            else:
                data["rules"][i] = row
            validate(data)
            if btn.split("+")[-1] in ("Left", "Right") and not messagebox.askokcancel(
                    "Primary button", "This intercepts native clicks and dragging. "
                    "Ctrl+Alt+F8 pauses MouseChord. Continue?"):
                return
            self.commit(data, i)
        except Exception as exc:
            messagebox.showerror("Check this binding", str(exc))

    def commit(self, data, i=None):
        write_config(CONFIG, data)
        self.config = data
        self.refresh()
        self.load(i)
        self.apply()

    def delete(self):
        if self.index is not None and messagebox.askyesno("Remove binding", "Remove this binding?"):
            data = copy.deepcopy(self.config)
            del data["rules"][self.index]
            self.commit(data)

    def layouts(self):
        w = dialog(self.root, "Choose a starter layout")
        label(w, "Starter layouts", 15, bold=True).pack(anchor="w")
        label(w, "These replace all saved bindings and timings. Export first to keep a copy.",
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
                title = next((k for k, v in PRESETS.items() if v == action), action)
                preview.insert("end", f"{btn:<20} {trigger:<18} {title}\n")
            preview.configure(state="disabled")

        def choose():
            if messagebox.askyesno("Replace bindings", "Apply " + name.get() + "?", parent=w):
                config = copy.deepcopy(DEFAULT)
                if LAYOUTS[name.get()]:
                    config["rules"] = copy.deepcopy(LAYOUTS[name.get()])
                self.commit(config, 0)
                w.destroy()

        picker.bind("<<ComboboxSelected>>", show)
        show()
        button(w, "Replace & enable", choose, True).pack()

    def templates(self):
        w = dialog(self.root, "Browse templates")
        label(w, f"Choose an action  •  {len(PRESETS)} templates", 14, bold=True).pack(anchor="w")
        label(w, "Search by name, key or action. Double-click a result to use it.",
              color=MUTED).pack(anchor="w", pady=(3, 10))
        category = tk.StringVar(value="All categories")
        term = tk.StringVar()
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
            tip.configure(text=PRESETS[items.get(row[0])].replace("\n", "  →  ") if row else "")

        def show(*args):
            items.delete(0, "end")
            for name, value in GROUPS.get(category.get(), PRESETS).items():
                if term.get().lower() in (name+" "+value).lower():
                    items.insert("end", name)
            if items.size():
                items.selection_set(0)
            preview()

        def use(event=None):
            row = items.curselection()
            if row:
                self.script(PRESETS[items.get(row[0])])
                w.destroy()

        items.bind("<<ListboxSelect>>", preview)
        items.bind("<Double-Button-1>", use)
        search.bind("<Return>", use)
        term.trace_add("write", show)
        category.trace_add("write", show)
        button(w, "Use template", use, True).pack(pady=(12, 0))
        show()
        search.focus_set()

    def recorder(self):
        if self.service:
            self.service.request(None)
        record(self.root, self.script)

    def timing(self):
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
            write_config(Path(path), self.config)

    def import_file(self):
        path = filedialog.askopenfilename(filetypes=[("MouseChord profiles", "*.json")])
        if not path:
            return
        try:
            data = read_config(Path(path))
            w = dialog(self.root, "Review before enabling")
            label(w, "Only import profiles you trust. Actions can open files and send input.",
                  bold=True).pack()
            text = tk.Text(w, width=76, height=18, wrap="word")
            text.insert("1.0", json.dumps(data, indent=2, ensure_ascii=False))
            text.configure(state="disabled")
            text.pack(pady=10)

            def accept():
                self.commit(data, 0 if data["rules"] else None)
                w.destroy()

            button(w, "Replace bindings & enable", accept, True).pack()
        except Exception as exc:
            messagebox.showerror("Could not import", str(exc))

    def help(self):
        w = dialog(self.root, "MouseChord quick guide")
        label(w, "One action per line", 15, bold=True).pack(anchor="w")
        label(w, "A preset replaces the editor. You can then add more steps.\n"
                 "Playback Instant ignores waits. Recorded restores the original timing.\n"
                 "Save & enable applies the entire saved list. Close to exit.", justify="left").pack(anchor="w")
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
        label(w, "Hold Forward and scroll for volume. Draw U or D for brightness.\n"
                 "Ctrl+Alt+F8 pauses all bindings. Minimize to keep remapping.",
              color=MUTED, justify="left").pack(anchor="w", pady=(12, 0))

    def apply(self):
        if self.service:
            self.service.request(self.config)

    def pause(self):
        if self.service:
            self.service.request(None if self.active else self.config)

    def poll(self):
        try:
            while True:
                state, message = self.service.status.get_nowait()
                self.message.set(message)
                if state != "notice":
                    self.active = state == "active"
                    self.toggle.configure(text="Pause" if self.active else "Enable")
                    self.badge.configure(text="ACTIVE" if self.active else "PAUSED")
        except queue.Empty:
            self.root.after(180, self.poll)

    def exit(self):
        if self.service:
            self.service.stop()
        self.root.destroy()


def main():
    check = "--check" in sys.argv
    handle = winio.one_instance() if not check else None
    if not check and not handle:
        winio.user.MessageBoxW(None, "MouseChord is already running.", "MouseChord", 0)
        return
    root = tk.Tk()
    if check:
        root.withdraw()
    editor = Editor(root, check)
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
        winio.close(handle)


if __name__ == "__main__":
    main()
