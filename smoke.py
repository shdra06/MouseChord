"""Windows CI smoke test. No keyboard or mouse events are synthesized."""
import os
import time
import tracemalloc
import tkinter as tk
from unittest.mock import patch

import winio
from engine import DEFAULT, Engine
from mousechord import Editor
from recorder import record


def main():
    root = tk.Tk()
    editor = Editor(root, check=True)
    root.update()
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
