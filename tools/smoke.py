"""Windows CI smoke test. No keyboard or mouse events are synthesized."""
import os
import time
import tracemalloc
import tkinter as tk
from unittest.mock import patch

from mousechord import winio
from mousechord.engine import DEFAULT, Engine
from mousechord.editor import Editor
from mousechord.recorder import record


def main():
    root = tk.Tk()
    failures = []
    root.report_callback_exception = lambda kind, exc, tb: failures.append(str(exc))
    editor = Editor(root, check=True)
    root.update()
    for size in ("960x632", "1170x810"):
        root.geometry(size)
        root.update()
        device = editor.device
        assert len(device.points) == 9, device.points
        for key, (x, y) in device.points.items():
            device.event_generate("<Button-1>", x=int(x), y=int(y))
            root.update()
            assert editor.val("Button") == key, (key, editor.val("Button"))
            assert device.target == key
        for name in ("Left", "Middle", "Right", "Back", "Forward"):
            coords = device.bbox("face"+name)
            x, y, x2, y2 = coords
            device.event_generate("<Button-1>", x=(x+x2)//2, y=(y+y2)//2)
            root.update()
            assert device.target == name, (name, device.target)
        editor.source("Mixed")
        editor.set("Trigger", "Gesture")
        editor.adapt()
        root.update()
        print("Editor check", size, "map", device.winfo_width(), device.winfo_height(),
              "macro height", editor.steps.winfo_height())
        assert not failures, failures
        assert editor.steps.winfo_height() >= 32
        editor.source("Keyboard")
        root.update()
        assert editor.device.target is None
        with patch("mousechord.editor.messagebox.askyesno", return_value=False):
            editor.choose_button("Back")
            assert editor.val("Source") == "Keyboard"
        with patch("mousechord.editor.messagebox.askyesno", return_value=True):
            editor.choose_button("Back")
        root.update()
    assert not failures, failures
    editor.hide()
    root.update()
    assert root.state() != "withdrawn", "Missing tray must keep editor reachable"
    with patch("mousechord.desktop.notify", return_value=True):
        from mousechord import desktop
        editor.tray = desktop.Tray()
        editor.hide()
        root.update()
        assert root.state() == "withdrawn"
        assert desktop.show_existing()
        root.update()
        editor.tray_event(editor.tray.commands.get(timeout=2))
        root.update()
        assert root.state() == "normal"
        editor.tray.close()
        editor.tray = None
    print("Visual editor and tray recovery OK")
    editor.layouts()
    root.update()
    for w in root.winfo_children():
        if isinstance(w, tk.Toplevel):
            w.destroy()
    editor.templates()
    root.update()
    for w in root.winfo_children():
        if isinstance(w, tk.Toplevel):
            w.destroy()
    root.update()
    record(root, editor.script)
    root.update()
    for w in root.winfo_children():
        if isinstance(w, tk.Toplevel):
            w.destroy()
    editor.exit()

    # CI only, short-lived hook with all outputs disabled.
    if os.environ.get("GITHUB_ACTIONS") == "true":
        with patch.object(winio, "play"):
            service = winio.Runtime()
            try:
                config = dict(DEFAULT, rules=[["*", "Key ctrl+shift+f10", "Tap", "noop"],
                                              ["*", "Back", "Tap", "noop"]])
                service.request(config)
                state, message = service.status.get(timeout=5)
                assert state == "active", message
                service.request(None)
                assert service.status.get(timeout=5)[0] == "paused"
                assert not service.hook and not service.registered
                print("Hook and hotkey lifecycle OK")
            finally:
                service.stop()

    sent = 0

    def count(action):
        nonlocal sent
        sent += 1

    e = Engine(DEFAULT, count)
    tracemalloc.start()
    start = time.perf_counter()
    for i in range(25000):
        e.event("Back", True, 2*i)
        e.event("Back", False, 2*i+1)
    elapsed = time.perf_counter()-start
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert sent == 25000 and not e.pending and not e.down
    print(f"Pure engine stress: {sent} taps, {elapsed:.3f} s, peak traced allocation {peak} bytes")


if __name__ == "__main__":
    main()
