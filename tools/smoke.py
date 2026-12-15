"""Windows CI smoke test. No keyboard or mouse events are synthesized."""
import os
import time
import tracemalloc
import tkinter as tk
from unittest.mock import patch

from mousechord import winio
from mousechord.engine import DEFAULT, Engine
from mousechord.editor import Editor
from mousechord.devices import describe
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
    small = describe(1, "small", 2, False)
    many = describe(2, "many", 14, True)
    editor.device_list([small, many])
    editor.switch_scope(small.key)
    root.update()
    assert set(device.points) == {"Left", "Right"}
    editor.switch_scope(many.key)
    editor.choose_button("Button14")
    root.update()
    assert device.page == 1 and device.target == "Button14"
    editor.observed(many.key, "Button14")
    assert "Button14" in device.seen
    editor.filter.set("forward triple")
    root.update()
    assert len(editor.table.get_children()) == 1
    editor.filter.set("")
    editor.choose_button("Back")
    editor.set("Button", "Forward")
    editor.script("switch")
    root.update()
    assert "Review" in editor.save_button["text"]
    def review():
        window = root.grab_current()
        if window is None:
            failures.append("Missing conflict review")
            return
        try:
            rows = next(w for w in window.winfo_children() if isinstance(w, tk.Listbox))
            assert "Forward in browser" in rows.get(0)
            children = [w for frame in window.winfo_children() for w in frame.winfo_children()]
            panels = [w.get("1.0", "end-1c") for w in children if isinstance(w, tk.Text)]
            assert panels == ["keys browserforward", "switch"], panels
            next(w for w in children if isinstance(w, tk.Button) and w["text"] == "Replace & enable").invoke()
        finally:
            if window.winfo_exists():
                window.destroy()
    root.after(150, review)
    with patch("mousechord.editor.write_config") as write, patch("mousechord.editor.messagebox.showerror") as error:
        editor.save()
        assert not error.called, error.call_args
        assert write.called, failures
        assert editor.config["rules"][0] == DEFAULT["rules"][0]
        assert editor.config["rules"][2][-1] == "switch"
        assert editor.shared["rules"][2][-1] == "keys browserforward"
    editor.device_list([small])
    assert editor.scope == many.key
    editor.switch_scope("")
    editor.device_list([])
    root.update()
    assert not failures, failures
    print("Device editor, search and conflict replacement OK")
    def find(window, caption):
        stack = [window]
        while stack:
            child = stack.pop()
            if isinstance(child, tk.Button) and child["text"] == caption:
                return child
            stack.extend(child.winfo_children())
        raise AssertionError(caption)

    assert editor.kind == "Preset" and not editor.rows["Playback"].winfo_ismapped()
    with patch("mousechord.editor.write_config") as write, patch("mousechord.editor.messagebox.showerror") as error:
        find(root,"+ Create combo").invoke()
        root.update()
        find(root.grab_current(),"Save combos & enable").invoke()
        root.update()
        assert not error.called, error.call_args
        assert write.called and editor.config["rules"][-2:] == [
            ["*","Left","Chord Forward","keys volumeup"],
            ["*","Left","Chord Back","keys volumedown"]]
        editor.action_tabs["Custom"].invoke()
        root.update()
        assert editor.kind == "Custom" and editor.steps["state"] == "normal"
        editor.add_step()
        root.update()
        find(root.grab_current(),"Replace steps").invoke()
        root.update()
        assert editor.proposal()[3] == "source Custom\nkeys volumeup"
        editor.script("source Recording\nspeed Instant\nkeys volumeup")
        root.update()
        assert editor.kind == "Recording" and editor.val("Playback")=="Instant"
        assert editor.proposal()[3] == "source Recording\nspeed Instant\nkeys volumeup"
        editor.load(2)
        editor.set("Trigger","Gesture")
        editor.adapt()
        root.update()
        editor.draw_button.invoke()
        root.update()
        window = root.grab_current()
        pad = next(w for w in window.winfo_children() if isinstance(w,tk.Canvas))
        pad.event_generate("<ButtonPress-1>",x=100,y=160)
        pad.event_generate("<B1-Motion>",x=100,y=70)
        pad.event_generate("<ButtonRelease-1>",x=215,y=70)
        root.update()
        find(window,"Use this path").invoke()
        root.update()
        assert editor.val("Detail") == "UR", (editor.val("Detail"),failures)
        editor.load(0)
    assert not failures, failures
    print("Combo builder, action sources and drawn gesture OK")
    find(root,"Live test").invoke()
    root.update()
    tester = editor.tester
    assert tester is not None and tester.w.grab_current() == tester.w
    trace = tester.session
    assert not trace.live and trace.bounds[2]-trace.bounds[0] > 200, trace.bounds
    x, y = trace.bounds[:2]
    trace.input("Forward",True,10,x+70,y+145,"*","")
    trace.motion(x+70,y+60,50)
    trace.input("Forward",False,100,x+70,y+60,"*","")
    trace.emit("Would run","Forward · Gesture U","Brighter")
    root.after(90,root.quit)
    root.mainloop()
    assert tester.subject["text"] == "Forward · Gesture U", failures
    assert tester.pad.find_withtag("stroke")
    for i in range(245):
        trace.emit("Down","Left",str(i))
    root.after(400,root.quit)
    root.mainloop()
    assert len(tester.items) == 200, (len(tester.items),failures)
    tester.clear()
    assert not tester.items
    tester.close()
    root.update()
    assert editor.tester is None and not failures, failures
    print("Live test dialog, event history, pad and cleanup OK")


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
    editor.templates("alt tab enter")
    root.update()
    window = root.grab_current()
    results = next(w for frame in window.winfo_children() for w in frame.winfo_children()
                   if isinstance(w, tk.Listbox))
    assert results.get(0) == "Switch + guarded Enter"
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

    for scale in (1.25, 1.5):
        with patch("mousechord.editor.scale_for", return_value=scale):
            root = tk.Tk()
            root.report_callback_exception = lambda kind, exc, tb: failures.append(str(exc))
            editor = Editor(root, check=True)
            root.geometry(f"{int(960*scale)}x{int(632*scale)}")
            editor.device_list([many])
            editor.source("Mixed")
            editor.set("Trigger", "Gesture")
            editor.adapt()
            root.update()
            assert editor.steps.winfo_height() >= 32, editor.steps.winfo_height()
            assert "Button6" in editor.device.points
            editor.live_test()
            root.update()
            assert editor.tester.pad.winfo_height() > 150
            assert editor.tester.table.winfo_height() >= 80
            editor.tester.close()
            assert not failures, failures
            editor.exit()
    print("Scaled editor layouts OK")

    # CI only, short-lived hook with all outputs disabled.
    if os.environ.get("GITHUB_ACTIONS") == "true":
        with patch.object(winio, "play"):
            service = winio.Runtime()
            try:
                config = dict(DEFAULT, rules=[["*", "Key ctrl+shift+f10", "Tap", "noop"],
                                              ["*", "Back", "Tap", "noop"]])
                service.request(config)
                def next_state():
                    while True:
                        status = service.status.get(timeout=5)
                        if status[0] in ("active", "paused", "error", "preview"):
                            return status
                state, message = next_state()
                assert service.listener, "Raw Input listener missing"
                assert state == "active", message
                from mousechord.diagnostics import TestSession
                dry = TestSession()
                service.request(config,test=dry)
                assert next_state()[0]=="preview" and service.hook
                assert dry.state=="Preview" and not service.registered
                watch = TestSession(live=True)
                service.request(config,test=watch,ending=dry)
                assert next_state()[0]=="active" and watch.state=="Live"
                assert dry.state=="Stopped" and service.registered
                service.request(config,ending=watch)
                assert next_state()[0]=="active" and service.test is None
                assert watch.state=="Stopped"
                print("Live test preview, real monitor and normal mode transitions OK")
                service.request(None)
                assert next_state()[0] == "paused"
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
