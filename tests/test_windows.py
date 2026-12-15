"""Run on a Windows runner. Never send real keys or change real displays."""
import ctypes
import sys
import threading
import unittest
from unittest.mock import patch

if sys.platform == "win32":
    from mousechord import winio as win


@unittest.skipUnless(sys.platform == "win32", "Windows native ABI")
class WindowsTests(unittest.TestCase):
    def test_sizes(self):
        is64 = ctypes.sizeof(ctypes.c_void_p) == 8
        self.assertEqual(ctypes.sizeof(win.Input), 40 if is64 else 28)
        self.assertEqual(ctypes.sizeof(win.MouseEvent), 32 if is64 else 24)

    def test_side_buttons(self):
        self.assertEqual(win.decode(0x20b, 1 << 16), ("Back", True))
        self.assertEqual(win.decode(0x20c, 2 << 16), ("Forward", False))
        self.assertEqual(win.decode(0x20a, (-120 & 65535) << 16), ("WheelDown", True))
        self.assertEqual(win.decode(0x20e, 120 << 16), ("WheelRight", True))

    def test_balanced_switch(self):
        with patch.object(win, "send") as send:
            win.switch(False, threading.Event())
            batch = send.call_args.args[0]
            self.assertEqual([(e.data.key.vk, e.data.key.flags) for e in batch],
                             [(18, 0), (9, 0), (9, 2), (18, 2)])

    def test_no_enter_after_success_or_focus_change(self):
        for panels in [[None], [17, None], [17, 18]]:
            with patch.object(win, "keys") as keys, patch.object(win, "switcher", side_effect=panels):
                win.switch(True, threading.Event())
                keys.assert_called_once_with([18, 9])

    def test_enter_if_switcher_persists(self):
        with patch.object(win, "keys") as keys, patch.object(win, "mods", return_value=""), \
                patch.object(win, "switcher", return_value=17):
            win.switch(True, threading.Event())
            self.assertEqual([c.args[0] for c in keys.call_args_list], [[18, 9], [13]])

    def test_partial_send_releases_pressed_keys(self):
        with patch.object(win, "inject", side_effect=[2, 1, 1]) as inject:
            with self.assertRaises(RuntimeError):
                win.keys([18, 9])
            self.assertEqual(inject.call_count, 3)

    def test_cancelled_playback(self):
        token = threading.Event()
        token.set()
        with patch.object(win, "keys") as keys:
            win.play([("keys", [13])], token)
            keys.assert_not_called()

    def test_unicode(self):
        with patch.object(win, "send") as send:
            win.type_text("a\U0001f600")
            self.assertEqual(len(send.call_args.args[0]), 6)

    def test_encoded_mouse_events(self):
        with patch.object(win, "send") as send:
            win.click("WheelDown")
            self.assertEqual(send.call_args.args[0][0].data.mouse.data, 2**32 - 120)
            win.click("Forward")
            self.assertEqual([e.data.mouse.flags for e in send.call_args.args[0]], [128, 256])

    def test_capture_preserves_order_and_timing(self):
        from mousechord.recorder import Capture
        r = Capture()
        r.key("lalt", True, 0)
        r.key("tab", True, 20)
        r.key("tab", False, 80)
        r.key("lalt", False, 95)
        r.close()
        self.assertEqual(r.lines, ["down lalt", "wait 20", "down tab", "wait 60",
                                   "up tab", "wait 15", "up lalt"])

    def test_interrupted_capture_closes_keys(self):
        from mousechord.recorder import Capture
        r = Capture()
        r.key("lalt", True, 0)
        r.key("tab", True, 20)
        r.close()
        self.assertEqual(r.lines[-2:], ["up tab", "up lalt"])

    def test_interrupted_play_releases_modifiers(self):
        token = threading.Event()
        with patch.object(win, "mods", return_value=""), patch.object(win, "send") as send:
            send.side_effect = lambda batch: token.set()
            win.play([("down", 164), ("up", 164)], token)
            self.assertEqual(send.call_count, 2)
            self.assertEqual(send.call_args.args[0][0].data.key.flags, 2)

    def test_saved_profile(self):
        from mousechord.editor import read_config, write_config, DEFAULT
        from pathlib import Path
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as tmp:
            file = Path(tmp) / "profile.json"
            write_config(file, DEFAULT)
            self.assertEqual(read_config(file), DEFAULT)

    def test_focus_change_discards_delayed_taps(self):
        from mousechord.engine import Engine
        from mousechord.templates import STARTER as DEFAULT
        log = []
        service = win.Runtime.__new__(win.Runtime)
        service.context = 111
        service.engine = Engine(DEFAULT, log.append)
        service.engine.event("Forward", True, 0)
        service.engine.event("Forward", False, 5)
        service.engine.event("Back", True, 10)
        with patch.object(win, "foreground", return_value=222):
            service.check_focus()
        service.engine.tick(1000)
        self.assertTrue(service.engine.event("Back", False, 1010))
        self.assertEqual(log, [])

    def test_primary_button_can_reach_editor(self):
        import os
        with patch.object(win, "at_point", return_value=21), patch.object(
                win, "pid", return_value=os.getpid()):
            self.assertTrue(win.keep_native("Left", win.W.POINT()))
            self.assertTrue(win.keep_native("Right", win.W.POINT()))
            self.assertFalse(win.keep_native("Back", win.W.POINT()))

    def test_tray_clicks_remain_native(self):
        def get_class(hwnd, buf, count):
            buf.value = "Shell_TrayWnd"
        with patch.object(win, "at_point", return_value=21), patch.object(
                win, "pid", return_value=0), patch.object(win, "ancestor", return_value=1), \
                patch.object(win, "class_name", side_effect=get_class):
            self.assertTrue(win.keep_native("Right", win.W.POINT()))

    def test_atomic_save_never_overwrites_neighbor(self):
        from mousechord.editor import write_config, DEFAULT
        from pathlib import Path
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "profile.json"
            neighbor = path.with_suffix(".tmp")
            neighbor.write_text("existing")
            write_config(path, DEFAULT)
            self.assertEqual(neighbor.read_text(), "existing")
            existing = path.read_bytes()
            with patch.object(Path, "replace", side_effect=PermissionError("busy")):
                with self.assertRaises(PermissionError):
                    write_config(path, dict(DEFAULT, gap=300))
            self.assertEqual(existing, path.read_bytes())
            self.assertEqual(list(path.parent.glob(".mousechord-*")), [])

    def test_mouse_abi_and_caps(self):
        from mousechord.rawinput import Packet, Header, usages
        self.assertEqual(ctypes.sizeof(Packet), ctypes.sizeof(Header)+24)
        self.assertEqual(Packet.buttons.offset, ctypes.sizeof(Header)+4)

        def fake_caps(kind, records, length, data):
            records[0][0], records[0][6] = 9, 1
            records[0][28], records[0][29] = 6, 8
            records[1][0], records[1][28] = 9, 12
            return 0
        self.assertEqual(usages(None, fake_caps, 2), {(9,6),(9,7),(9,8),(9,12)})

    def test_mouse_profile_validation(self):
        from mousechord.editor import DEFAULT, validate
        key = "a"*24
        self.assertTrue(validate(dict(DEFAULT, devices={key:DEFAULT})))
        for child in (dict(DEFAULT, devices={}), dict(DEFAULT, rules=[["*", "Key alt+j", "Tap", "noop"]])):
            with self.assertRaises(ValueError):
                validate(dict(DEFAULT, devices={key:child}))
        global_key = [["*", "Key ctrl+j", "Tap", "switch"]]
        mouse = dict(DEFAULT, rules=[["*", "Button8", "Tap", "keys ctrl+j"]])
        with self.assertRaises(ValueError):
            validate(dict(DEFAULT, rules=global_key, devices={key:mouse}))

    def test_single_mouse_fast_path_and_hotplug(self):
        from mousechord.devices import describe
        from mousechord.engine import DEFAULT, parse
        from types import SimpleNamespace
        a, b = describe(10, "mouse-a", 3, False), describe(20, "mouse-b", 8, True)
        service = win.Runtime.__new__(win.Runtime)
        service.route, service.timer, service.active = None, None, True
        events = []
        service.enqueue = events.append
        service.listener = SimpleNamespace(items={a.handle:a})
        service.config = dict(DEFAULT, devices={a.key:dict(DEFAULT, rules=[["*", "Middle", "Instant", "switch"]])})
        service.rebuild()
        self.assertIsNone(service.route)
        service.engine.event("Middle", True, 0)
        self.assertEqual(events, [parse("switch")])
        service.listener.items[b.handle] = b
        service.rebuild()
        self.assertEqual(set(service.route.engines), {10,20})
        del service.listener.items[a.handle]
        service.rebuild()
        self.assertFalse(service.engine.event("Middle", True, 1))
        self.assertIsNone(service.route)

    def test_real_callback_to_playback_without_raw_reports(self):
        # Exercise the actual ctypes message decoder, active profile, queue and
        # SendInput batch construction. No desktop events are emitted.
        import os
        import queue
        from types import SimpleNamespace
        from mousechord.devices import describe
        from mousechord.templates import STARTER as DEFAULT
        from mousechord.bindings import combo_plan
        config, _, _ = combo_plan(DEFAULT,"Left",[("Forward","keys volumeup"),("Back","keys volumedown")])
        service = win.Runtime.__new__(win.Runtime)
        service.route, service.timer, service.active = None, None, True
        service.context = None
        service.config = config
        service.listener = SimpleNamespace(items={1:describe(1,"mouse",8,True),2:describe(2,"pad",3,False)})
        service.tasks = queue.Queue(12)
        service.status = queue.SimpleQueue()
        service.closing = threading.Event()
        service.token = threading.Event()
        service.rebuild()
        self.assertIsNone(service.route)
        def hook(msg, button=0, x=150, y=150):
            data = win.MouseEvent(win.W.POINT(x,y),button<<16,0,0,0)
            return service.mouse(0,msg,ctypes.addressof(data))
        with patch.object(win, "foreground", return_value=17), patch.object(win,"pid",return_value=os.getpid()), \
                patch.object(win,"chain",return_value=0), patch.object(win,"mods",return_value=""), \
                patch.object(win,"set_timer",return_value=4), patch.object(win,"kill_timer"), \
                patch.object(win,"send") as sent:
            self.assertEqual(hook(0x201),0)
            for button in (2,1):
                self.assertEqual(hook(0x20b,button),1)
                self.assertEqual(hook(0x20c,button),1)
            self.assertEqual(hook(0x202),0)
            self.assertEqual(service.tasks.qsize(),2)
            for expected in (175,174):
                win.play(service.tasks.get_nowait()[1],service.token)
                self.assertEqual([(i.data.key.vk,i.data.key.flags) for i in sent.call_args.args[0]],
                                 [(expected,1),(expected,3)])
            hook(0x20b,2)
            hook(0x200,y=55)
            hook(0x20c,2)
            self.assertEqual(service.tasks.get_nowait()[1],[("light",10)])
            hook(0x20b,1)
            hook(0x20c,1)
            self.assertEqual(service.tasks.get_nowait()[1],[("confirm","")])
            self.assertTrue(service.tasks.empty())

    def test_editor_keeps_macros_out_of_input_fields(self):
        from mousechord.engine import parse
        for action in ("keys volumeup", "keys volumedown", "confirm", "switch", "light -10"):
            self.assertTrue(win.safe_in_editor(parse(action)))
        for action in ("text hello", "keys ctrl+w", "click Left", "open calc.exe", "keys volumeup\nkeys enter"):
            self.assertFalse(win.safe_in_editor(parse(action)))

    def test_preview_input_never_sends_output_and_honors_scope(self):
        import os
        import queue
        from mousechord.diagnostics import TestSession
        from mousechord.templates import STARTER as DEFAULT
        from mousechord.bindings import combo_plan
        cfg, _, _ = combo_plan(DEFAULT,"Left",[("Forward","keys volumeup"),("Back","keys volumedown")])
        cfg["rules"].append(["chrome.exe","Middle","Tap","keys ctrl+w"])
        service = win.Runtime.__new__(win.Runtime)
        service.test = TestSession(app="chrome.exe",bounds=(20,20,400,400))
        service.context, service.timer, service.listener, service.route = None,None,None,None
        service.closing = threading.Event()
        service.token = threading.Event()
        service.status,service.tasks = queue.SimpleQueue(),queue.Queue(12)
        service.active, service.config = True,cfg
        service.rebuild()
        def hook(msg,b=0,x=100,y=100):
            data = win.MouseEvent(win.W.POINT(x,y),b<<16,0,0,0)
            self.assertEqual(service.mouse(0,msg,ctypes.addressof(data)),0)
        with patch.object(win,"foreground",return_value=1),patch.object(win,"pid",return_value=os.getpid()), \
                patch.object(win,"set_timer",return_value=1),patch.object(win,"kill_timer"), \
                patch.object(win,"chain",return_value=0),patch.object(win,"mods",return_value=""), \
                patch.object(win,"send") as send:
            hook(0x201)
            for b in (2,1):
                hook(0x20b,b)
                hook(0x20c,b)
            hook(0x202)
            hook(0x20b,2)
            hook(0x200,y=22)
            hook(0x20c,2)
            hook(0x207)
            hook(0x208)
            hook(0x20b,1,x=405)
            hook(0x20c,1,x=405)
            send.assert_not_called()
        self.assertTrue(service.active)
        self.assertTrue(service.tasks.empty())
        actions = [e.subject for e in service.test.events if e.stage=="Would run"]
        self.assertEqual(actions,["Left · Chord Forward","Left · Chord Back","Forward · Gesture U","Middle · Tap"])

    def test_test_session_panic_wins_over_close(self):
        from mousechord.diagnostics import TestSession
        from mousechord.engine import DEFAULT
        service = win.Runtime.__new__(win.Runtime)
        service.registered,service.active = {},True
        service.engine = service.route = service.timer = service.hook = None
        service.token = threading.Event()
        service.test = session = TestSession()
        with patch.object(win,"unregister"):
            service.disable()
            service.configure(DEFAULT,ending=session)
        self.assertIsNone(service.test)
        self.assertFalse(service.active)
        self.assertEqual(session.state,"Stopped")

    def test_real_output_diagnostics(self):
        import os
        import queue
        from mousechord.diagnostics import TestSession
        from mousechord.engine import parse
        service = win.Runtime.__new__(win.Runtime)
        service.closing, service.token = threading.Event(),threading.Event()
        service.tasks,service.status = queue.Queue(12),queue.SimpleQueue()
        service.test = TestSession(live=True)
        def fail(action,token):
            service.closing.set()
            raise RuntimeError("Display unavailable")
        with patch.object(win,"foreground",return_value=12),patch.object(win,"pid",return_value=os.getpid()), \
                patch.object(win,"play",side_effect=fail):
            service.enqueue(parse("keys ctrl+w"))
            self.assertTrue(service.tasks.empty())
            service.enqueue(parse("light 10"))
            self.assertFalse(service.tasks.empty())
            service.worker()
        self.assertEqual([e.stage for e in service.test.events],["Blocked","Failed"])
        self.assertIn("Display unavailable",service.test.events[-1].detail)

    def test_preview_per_device_never_replays_unmapped_native_edges(self):
        import queue
        from types import SimpleNamespace
        from mousechord.devices import describe
        from mousechord.diagnostics import TestSession
        from mousechord.templates import STARTER as DEFAULT
        first,second = describe(1,"dev-a",5,False),describe(2,"dev-b",5,False)
        service = win.Runtime.__new__(win.Runtime)
        service.active, service.route, service.timer = True,None,None
        service.status = queue.SimpleQueue()
        service.listener = SimpleNamespace(items={1:first,2:second})
        service.test = TestSession(bounds=(0,0,200,200))
        service.config = dict(DEFAULT, devices={second.key:dict(DEFAULT,rules=[])})
        with patch.object(win,"forward") as native, patch.object(win,"send") as send:
            service.rebuild()
            route = service.route
            self.assertIsNotNone(route)
            for down, t in ((True,1),(False,10)):
                route.hook("Back",down,t,100,100,"*","")
                route.raw(second.handle,"Back",down,t+1)
            route.cancel(stop=True)
            native.assert_not_called()
            send.assert_not_called()
        self.assertTrue(any(e.stage=="Unbound" and second.key[:5] in e.detail for e in service.test.events))

    def test_decode_guards_zero_wheel_and_invalid_xbutton(self):
        self.assertEqual(win.decode(0x20a, 0), (None, False))
        self.assertEqual(win.decode(0x20e, 0), (None, False))
        self.assertEqual(win.decode(0x20b, 0), (None, False))
        self.assertEqual(win.decode(0x20b, 3 << 16), (None, False))

    def test_key_populates_scancode_preserving_flags(self):
        alt = win.key(18)
        self.assertEqual((alt.data.key.vk, alt.data.key.flags), (18, 0))
        self.assertGreater(alt.data.key.scan, 0)
        vol = win.key(175)
        self.assertEqual((vol.data.key.vk, vol.data.key.flags), (175, 1))
        uni = win.key(0, False, 0x41)
        self.assertEqual((uni.data.key.vk, uni.data.key.scan, uni.data.key.flags), (0, 0x41, 4))

    def test_mixed_chord_and_media_keys_with_held_modifiers(self):
        with patch.object(win, "send") as send, patch.object(win, "mods", return_value="ctrl"):
            win.play([("keys", [17, 9])], threading.Event())
            sent = [(e.data.key.vk, e.data.key.flags) for e in send.call_args.args[0]]
            self.assertEqual(sent, [(9, 0), (9, 2)])
        with patch.object(win, "send") as send, patch.object(win, "mods", return_value="shift"):
            win.play([("keys", [175])], threading.Event())
            sent = [(e.data.key.vk, e.data.key.flags) for e in send.call_args.args[0]]
            self.assertEqual(sent, [(175, 1), (175, 3)])
        with patch.object(win, "mods", return_value="alt"), patch.object(win, "now", side_effect=[0, 2000]):
            with self.assertRaises(RuntimeError):
                win.play([("keys", [17, 9])], threading.Event())

    def test_worker_global_actions_survive_focus_change(self):
        import queue
        from mousechord.engine import parse
        service = win.Runtime.__new__(win.Runtime)
        service.closing, service.token = threading.Event(), threading.Event()
        service.tasks, service.status = queue.Queue(12), queue.SimpleQueue()
        played = []
        def record_play(action, token):
            played.append(action)
            if len(played) == 2:
                service.closing.set()
        with patch.object(win, "foreground", side_effect=[10, 10, 10, 20, 20, 20]), \
                patch.object(win, "pid", return_value=999999), \
                patch.object(win, "play", side_effect=record_play):
            service.enqueue(parse("keys ctrl+w"))
            service.enqueue(parse("keys volumeup"))
            service.enqueue(parse("light 10"))
            service.worker()
        self.assertEqual(played, [parse("keys volumeup"), parse("light 10")])

    def test_occupied_panic_hotkey_keeps_mouse_buttons_active(self):
        import queue
        from mousechord.engine import DEFAULT
        service = win.Runtime.__new__(win.Runtime)
        service.status, service.commands = queue.SimpleQueue(), queue.SimpleQueue()
        service.tasks = queue.Queue(12)
        service.token = threading.Event()
        service.closing = threading.Event()
        service.registered, service.active = {}, False
        service.engine = service.route = service.listener = service.hook = service.timer = None
        service.callback = None
        service.context = None
        cfg = dict(DEFAULT, rules=[["*", "Key ctrl+shift+f10", "Tap", "noop"], ["*", "Back", "Tap", "confirm"]])
        with patch.object(win, "register", return_value=0), \
                patch.object(win, "unregister"), \
                patch.object(win, "install", return_value=123) as install, \
                patch.object(win, "unhook"), \
                patch.object(win, "kill_timer"):
            service.configure(cfg)
            self.assertTrue(service.active)
            self.assertEqual(service.hook, 123)
            install.assert_called_once()
            statuses = []
            while not service.status.empty():
                statuses.append(service.status.get_nowait())
            self.assertEqual(statuses[0][0], "active")
            self.assertTrue(any(s[0] == "notice" and "Ctrl+Alt+F8" in s[1] for s in statuses))
        with patch.object(win, "register", return_value=0), \
                patch.object(win, "unregister"):
            kb_only = dict(DEFAULT, rules=[["*", "Key ctrl+shift+f10", "Tap", "noop"]])
            with self.assertRaises(RuntimeError):
                service.configure(kb_only)

    def test_uipi_blocked_native_replay_does_not_disable_runtime(self):
        import queue
        from types import SimpleNamespace
        from mousechord.devices import describe
        from mousechord.templates import STARTER as DEFAULT
        a, b = describe(1, "dev-a", 5, False), describe(2, "dev-b", 5, False)
        service = win.Runtime.__new__(win.Runtime)
        service.active, service.route, service.timer, service.context = True, None, None, None
        service.status, service.tasks = queue.SimpleQueue(), queue.Queue(12)
        service.closing, service.token = threading.Event(), threading.Event()
        service.listener = SimpleNamespace(items={1: a, 2: b})
        service.config = dict(DEFAULT, devices={b.key: dict(DEFAULT, rules=[])})
        service.rebuild()
        with patch.object(win, "forward", side_effect=RuntimeError("Input blocked")):
            service.route.hook("Back", True, 0, 0, 0, "*", "")
            service.route.tick(90)
        self.assertTrue(service.active)
        self.assertEqual(service.status.get_nowait(), ("notice", "Input blocked"))

    def test_uwp_application_frame_host_resolution(self):
        with patch.object(win, "executable", side_effect=["applicationframehost.exe", "systemsettings.exe"]), \
                patch.object(win, "find_child", return_value=42), \
                patch.object(win, "pid", return_value=777):
            self.assertEqual(win.window_exe(10, 555), "systemsettings.exe")

    def test_real_windows_runtime_hook_rawinput_and_sendinput_end_to_end(self):
        import time
        from mousechord.diagnostics import TestSession
        from mousechord.engine import DEFAULT
        service = win.Runtime()
        try:
            self.assertTrue(service.ready.wait(2))
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline and not (service.listener and service.listener.items):
                time.sleep(0.02)
            self.assertIsNotNone(service.listener)
            self.assertGreater(len(service.listener.items), 0)

            received = []
            orig_receive = service.listener.receive
            def spy_receive(msg):
                received.append(msg.message)
                return orig_receive(msg)
            service.listener.receive = spy_receive

            watch = TestSession(live=True)
            cfg = dict(DEFAULT, rules=[["*", "Back", "Tap", "down shift\nup shift"]])
            service.request(cfg, test=watch)
            state = None
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline:
                try:
                    kind, msg = service.status.get(timeout=0.05)
                    if kind in ("active", "error"):
                        state = (kind, msg)
                        break
                except Exception:
                    pass
            self.assertEqual(state[0], "active", state)
            self.assertTrue(service.hook)

            # Trigger real WM_INPUT through the registered HWND_MESSAGE window and GetMessageW pump.
            win.send([
                win.Input(0, win.Data(mouse=win.Mouse(1, 0, 0, 1, 0, 0))),
                win.Input(0, win.Data(mouse=win.Mouse(-1, 0, 0, 1, 0, 0))),
            ])
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline and not received:
                time.sleep(0.02)
            self.assertTrue(received, "RawInput WM_INPUT did not reach Runtime.pump()")

            # Run real mouse callback -> Engine -> worker -> real SendInput.
            down = win.MouseEvent(win.W.POINT(180, 180), 1 << 16, 0, 0, 0)
            up = win.MouseEvent(win.W.POINT(180, 180), 1 << 16, 0, 0, 0)
            with patch.object(win, "chain", return_value=0), patch.object(win, "mods", return_value=""), \
                    patch.object(win, "foreground", return_value=12345), patch.object(win, "pid", return_value=999999), \
                    patch.object(win, "set_timer", return_value=1), patch.object(win, "kill_timer"):
                self.assertEqual(service.mouse(0, 0x20b, ctypes.addressof(down)), 1)
                self.assertEqual(service.mouse(0, 0x20c, ctypes.addressof(up)), 1)
                deadline = time.monotonic() + 2
                while time.monotonic() < deadline and not any(e.stage in ("Sent", "Failed") for e in watch.events):
                    time.sleep(0.02)
            stages = [e.stage for e in watch.events]
            self.assertIn("Matched", stages)
            self.assertIn("Sent", stages, watch.events)
        finally:
            service.stop()

    def test_editor_numlock_search_and_clean_step_append(self):
        import tkinter as tk
        from types import SimpleNamespace
        from mousechord.editor import Editor
        root = tk.Tk()
        try:
            editor = Editor(root, check=True)
            editor.action_tabs["Custom"].invoke()
            editor.steps.delete("1.0", "end")
            editor.steps.insert("1.0", "keys ctrl+c\n")
            editor.add_step()
            root.update()
            win_dialog = root.grab_current()
            stack = [win_dialog]
            append_btn = None
            while stack:
                w = stack.pop()
                if w.winfo_class() == "Button" and w["text"] == "Append step":
                    append_btn = w
                    break
                stack.extend(w.winfo_children())
            append_btn.invoke()
            root.update()
            self.assertEqual(editor.steps.get("1.0", "end-1c"), "keys ctrl+c\nkeys volumeup")
            with patch.object(editor, "templates") as tmpl:
                ret = editor.type_preset(SimpleNamespace(char="v", state=0x8))
                self.assertEqual(ret, "break")
                tmpl.assert_called_once_with("v")
                ret_ctrl = editor.type_preset(SimpleNamespace(char="v", state=0x4))
                self.assertIsNone(ret_ctrl)
            editor.exit()
        finally:
            try:
                root.destroy()
            except tk.TclError:
                pass

    def test_coordinate_click_and_capture_screen_clicks(self):
        from mousechord.recorder import Capture
        with patch.object(win, "set_cursor") as move, patch.object(win, "send") as send:
            win.click(("Left", 450, 320))
            move.assert_called_once_with(450, 320)
            self.assertEqual([e.data.mouse.flags for e in send.call_args.args[0]], [2, 4])
        c = Capture()
        c.key("lalt", True, 0)
        c.key("lalt", True, 15)  # OS auto-repeat ignored while held
        c.key("c", True, 20)
        c.key("c", False, 30)
        c.key("lalt", False, 40)
        c.click("Left", 100, 450, 320)
        c.close()
        self.assertEqual(c.lines, ["down lalt", "wait 20", "down c", "wait 10", "up c",
                                   "wait 10", "up lalt", "wait 60", "click Left 450 320"])

    def test_editor_starts_empty_and_supports_shortcut_combo_and_clear_all(self):
        import tkinter as tk
        from mousechord.editor import Editor
        root = tk.Tk()
        try:
            editor = Editor(root, check=True)
            self.assertEqual(editor.config["rules"], [])
            self.assertEqual(editor.count["text"], "Bindings · 0")
            editor.choose_button("Back")
            editor.set("Trigger", "Hold")
            editor.adapt()
            editor.action_tabs["Shortcut"].invoke()
            self.assertEqual(editor.kind, "Shortcut")
            editor.set("Combo", "alt+c")
            root.update()
            self.assertIn("Press Alt + C", editor.steps.get("1.0", "end-1c"))
            with patch("mousechord.editor.write_config") as write:
                editor.save()
                self.assertTrue(write.called)
            self.assertEqual(editor.config["rules"], [["*", "Back", "Hold", "keys alt+c"]])
            self.assertEqual(editor.table.item("0", "values")[2], "Key · Alt + C")
            editor.load(0)
            self.assertEqual(editor.kind, "Shortcut")
            self.assertEqual(editor.val("Combo"), "alt+c")
            editor.action_tool.invoke()  # "Add more steps…" -> Custom
            self.assertEqual(editor.kind, "Custom")
            self.assertEqual(editor.steps.get("1.0", "end-1c").strip(), "keys alt+c")
            with patch("mousechord.editor.messagebox.askyesno", return_value=True), \
                    patch("mousechord.editor.write_config"):
                editor.clear_all()
            self.assertEqual(editor.config["rules"], [])
            self.assertEqual(editor.count["text"], "Bindings · 0")
            editor.exit()
        finally:
            try:
                root.destroy()
            except tk.TclError:
                pass

    def test_recorder_shows_live_steps_and_never_records_start_stop(self):
        import tkinter as tk
        from tkinter import ttk
        from mousechord.recorder import record
        root = tk.Tk()
        try:
            accepted = []
            w = record(root, accepted.append)
            root.update()
            stack = [w]
            buttons, texts = {}, []
            while stack:
                item = stack.pop()
                if isinstance(item, (tk.Button, ttk.Button)):
                    buttons[item["text"]] = item
                elif isinstance(item, tk.Text):
                    texts.append(item)
                stack.extend(item.winfo_children())
            self.assertIn("Start recording", buttons)
            self.assertIn("Stop", buttons)
            self.assertIn("Use recording", buttons)
            self.assertTrue(texts)
            self.assertIn("appear here", texts[0].get("1.0", "end-1c"))
            buttons["Start recording"].invoke()
            root.update()
            buttons["Stop"].invoke()
            root.update()
            w.destroy()
        finally:
            try:
                root.destroy()
            except tk.TclError:
                pass

    def test_capture_shortcut_pins_callback_handles_alt_c_and_generic_presets(self):
        import gc
        import time
        import tkinter as tk
        from mousechord.recorder import KeyEvent, capture_shortcut
        from mousechord.templates import GROUPS
        from mousechord.engine import parse
        self.assertIn("Generic keys", GROUPS)
        self.assertGreaterEqual(len(GROUPS["Generic keys"]), 25)
        for script in GROUPS["Generic keys"].values():
            parse(script)
        root = tk.Tk()
        try:
            chosen = []
            with patch.object(win, "install", return_value=777), patch.object(win, "unhook"):
                w = capture_shortcut(root, chosen.append)
                gc.collect()
                self.assertIsNotNone(w._hook_cb)
                cb = w._hook_cb
                alt_down = KeyEvent(164, 56, 0, 0, 0)
                c_down = KeyEvent(67, 46, 0, 0, 0)
                c_up = KeyEvent(67, 46, 128, 0, 0)
                alt_up = KeyEvent(164, 56, 128, 0, 0)
                self.assertEqual(cb(0, 0x104, ctypes.addressof(alt_down)), 1)
                self.assertEqual(cb(0, 0x104, ctypes.addressof(c_down)), 1)
                self.assertEqual(cb(0, 0x105, ctypes.addressof(c_up)), 1)
                self.assertEqual(cb(0, 0x101, ctypes.addressof(alt_up)), 1)
                deadline = time.monotonic() + 1.0
                while time.monotonic() < deadline and not chosen:
                    root.update()
                    time.sleep(0.01)
                self.assertEqual(chosen, ["alt+c"])
        finally:
            try:
                root.destroy()
            except tk.TclError:
                pass

    def test_capture_shortcut_single_modifier_and_extended_keys(self):
        import time
        import tkinter as tk
        from mousechord.recorder import KeyEvent, capture_shortcut
        root = tk.Tk()
        try:
            chosen = []
            with patch.object(win, "install", return_value=778), patch.object(win, "unhook"):
                w = capture_shortcut(root, chosen.append)
                cb = w._hook_cb
                alt_down = KeyEvent(164, 56, 0, 0, 0)
                alt_up = KeyEvent(164, 56, 128, 0, 0)
                self.assertEqual(cb(0, 0x104, ctypes.addressof(alt_down)), 1)
                self.assertEqual(cb(0, 0x101, ctypes.addressof(alt_up)), 1)
                deadline = time.monotonic() + 1.0
                while time.monotonic() < deadline and not chosen:
                    root.update()
                    time.sleep(0.01)
                self.assertEqual(chosen, ["alt"])
            chosen.clear()
            with patch.object(win, "install", return_value=779), patch.object(win, "unhook"):
                w = capture_shortcut(root, chosen.append)
                cb = w._hook_cb
                oem_down = KeyEvent(226, 86, 0, 0, 0)
                oem_up = KeyEvent(226, 86, 128, 0, 0)
                self.assertEqual(cb(0, 0x100, ctypes.addressof(oem_down)), 1)
                self.assertEqual(cb(0, 0x101, ctypes.addressof(oem_up)), 1)
                deadline = time.monotonic() + 1.0
                while time.monotonic() < deadline and not chosen:
                    root.update()
                    time.sleep(0.01)
                self.assertEqual(chosen, ["oem102"])
        finally:
            try:
                root.destroy()
            except tk.TclError:
                pass

    def test_switcher_shortcuts_allowed_in_editor_and_win11_switcher_recognized(self):
        import os
        import queue
        from mousechord.bindings import keywords, matches, preview
        from mousechord.engine import parse
        from mousechord.templates import GROUPS
        self.assertEqual(GROUPS["Switching & windows"]["Alt+Tab switcher (stay open)"], "keys ctrl+alt+tab")
        self.assertIn("ctrl+alt+tab", preview("keys alt+tab").lower())
        self.assertIn("keep it open", preview("keys ctrl+alt+tab").lower())
        self.assertTrue(matches("stay open overlay", "Alt+Tab switcher (stay open)", "keys ctrl+alt+tab", keywords("keys ctrl+alt+tab")))
        for allowed in ("keys alt+tab", "keys lalt+tab", "keys ctrl+alt+tab", "keys alt+shift+tab", "keys win+tab", "keys alt+esc"):
            self.assertTrue(win.safe_in_editor(parse(allowed)), allowed)
        for blocked in ("keys alt+f4", "keys tab+alt", "keys ctrl+tab", "keys alt+tab\nkeys enter"):
            self.assertFalse(win.safe_in_editor(parse(blocked)), blocked)
        def fake_class(hwnd, buf, size):
            buf.value = "XamlExplorerHostIslandWindow"
            return len(buf.value)
        with patch.object(win, "foreground", return_value=42), \
                patch.object(win, "class_name", side_effect=fake_class), \
                patch.object(win, "pid", return_value=99), \
                patch.object(win, "executable", return_value="explorer.exe"):
            self.assertEqual(win.switcher(), 42)
        service = win.Runtime.__new__(win.Runtime)
        service.test = None
        service.closing, service.token = threading.Event(), threading.Event()
        service.status, service.tasks = queue.SimpleQueue(), queue.Queue(12)
        service.last_busy = 0
        with patch.object(win, "foreground", return_value=1), patch.object(win, "pid", return_value=os.getpid()):
            service.enqueue(parse("keys alt+tab"))
            service.enqueue(parse("keys ctrl+alt+tab"))
        self.assertEqual(service.tasks.qsize(), 2)
        self.assertTrue(service.status.empty())

    def test_individual_and_total_reset_custom_layouts_and_apply_to_all(self):
        import copy
        import tempfile
        import tkinter as tk
        from pathlib import Path
        from mousechord.devices import describe
        from mousechord.editor import Editor, CUSTOM_PRESET_LABEL, read_layouts, write_layouts
        from mousechord.engine import DEFAULT
        with tempfile.TemporaryDirectory() as tmp:
            layouts_path = Path(tmp) / "layouts.json"
            root = tk.Tk()
            try:
                with patch("mousechord.editor.CUSTOM_LAYOUTS", layouts_path):
                    editor = Editor(root, check=True)
                    cfg = copy.deepcopy(DEFAULT)
                    cfg["gap"] = 340
                    cfg["rules"] = [
                        ["*", "Back", "Tap", "keys ctrl+alt+tab"],
                        ["*", "Back", "Hold", "keys win+tab"],
                        ["*", "Forward", "Tap", "keys browserforward"],
                        ["*", "Key ctrl+shift+k", "Tap", "keys play"],
                    ]
                    editor.shared = editor.config = cfg
                    editor.refresh()
                    editor.load(0)
                    root.update()
                    # Individual button reset removes only Back rules and updates toolbar state.
                    self.assertEqual(editor.reset_item_btn["text"], "Reset Back")
                    with patch("mousechord.editor.messagebox.askyesno", return_value=True), \
                            patch("mousechord.editor.write_config"):
                        editor.reset_control()
                    self.assertEqual(
                        editor.config["rules"],
                        [["*", "Forward", "Tap", "keys browserforward"],
                         ["*", "Key ctrl+shift+k", "Tap", "keys play"]],
                    )
                    # Save custom layout and reload via Layouts dialog.
                    sample = copy.deepcopy(editor.shared)
                    write_layouts({"My Work": sample}, layouts_path)
                    self.assertIn("My Work", read_layouts(layouts_path))
                    editor.layouts()
                    root.update()
                    dlg = root.grab_current()
                    self.assertIsNotNone(dlg)
                    dlg.destroy()
                    # Promote a single mouse profile to All mice while keeping global keyboard shortcuts.
                    dev = describe(7, "Gaming Mouse", 5, True)
                    custom_mouse = copy.deepcopy(DEFAULT)
                    custom_mouse["hold"] = 320
                    custom_mouse["rules"] = [["*", "Back", "Tap", "keys alt+c"]]
                    editor.profiles[dev.key] = custom_mouse
                    editor.device_list([dev])
                    editor.switch_scope(dev.key)
                    self.assertEqual(editor.share_all_button.winfo_manager(), "pack")
                    with patch("mousechord.editor.messagebox.askyesno", return_value=True), \
                            patch("mousechord.editor.write_config"):
                        editor.apply_to_all()
                    self.assertEqual(editor.scope, "")
                    self.assertNotIn(dev.key, editor.profiles)
                    self.assertEqual(
                        editor.shared["rules"],
                        [["*", "Back", "Tap", "keys alt+c"], ["*", "Key ctrl+shift+k", "Tap", "keys play"]],
                    )
                    # Total reset clears shared rules, per-mouse overrides, and timing.
                    editor.profiles[dev.key] = copy.deepcopy(custom_mouse)
                    with patch("mousechord.editor.messagebox.askyesno", return_value=True), \
                            patch("mousechord.editor.write_config"):
                        editor.total_reset()
                    self.assertEqual(editor.shared, DEFAULT)
                    self.assertEqual(editor.profiles, {})
                    editor.reset_dialog()
                    root.update()
                    rdlg = root.grab_current()
                    self.assertIsNotNone(rdlg)
                    rdlg.destroy()
                    editor.exit()
            finally:
                try:
                    root.destroy()
                except tk.TclError:
                    pass

    def test_integrated_tabs_preserve_drafts_mixed_capture_and_app_choices(self):
        import time
        import tkinter as tk
        from mousechord.editor import CUSTOM_PRESET_LABEL, Editor
        from mousechord.recorder import KeyEvent, capture_shortcut
        apps = win.running_apps()
        self.assertIsInstance(apps, list)
        root = tk.Tk()
        try:
            editor = Editor(root, check=True)
            # Switching Key combo -> Preset -> Key combo keeps custom combo untouched (no modal hijack).
            editor.action_tabs["Shortcut"].invoke()
            editor.set("Combo", "alt+c")
            editor.action_tabs["Preset"].invoke()
            self.assertEqual(editor.kind, "Preset")
            self.assertEqual(editor.val("Preset"), CUSTOM_PRESET_LABEL)
            self.assertIsNone(root.grab_current())
            editor.action_tabs["Shortcut"].invoke()
            self.assertEqual(editor.val("Combo"), "alt+c")
            # Switching Custom -> Preset -> Custom restores custom multi-step draft.
            editor.action_tabs["Custom"].invoke()
            editor.steps.delete("1.0", "end")
            editor.steps.insert("1.0", "keys alt+c\nwait 100\nkeys enter")
            editor.action_tabs["Preset"].invoke()
            editor.action_tabs["Custom"].invoke()
            self.assertEqual(editor.steps.get("1.0", "end-1c").strip(), "keys alt+c\nwait 100\nkeys enter")
            # Mixed mode exposes modifier capture button and App list refreshes cleanly.
            editor.source("Mixed")
            self.assertEqual(editor.shortcut_capture_btn.winfo_manager(), "pack")
            editor.refresh_app_choices()
            self.assertIn("*", editor.fields["App"][1]["values"])
            # modifiers_only capture returns modifiers cleanly even when a letter is pressed while held.
            chosen = []
            with patch.object(win, "install", return_value=780), patch.object(win, "unhook"):
                w = capture_shortcut(root, chosen.append, modifiers_only=True)
                cb = w._hook_cb
                ctrl_d = KeyEvent(162, 29, 0, 0, 0)
                shift_d = KeyEvent(160, 42, 0, 0, 0)
                k_d = KeyEvent(75, 37, 0, 0, 0)
                k_u = KeyEvent(75, 37, 128, 0, 0)
                shift_u = KeyEvent(160, 42, 128, 0, 0)
                ctrl_u = KeyEvent(162, 29, 128, 0, 0)
                for ev, msg in ((ctrl_d, 0x100), (shift_d, 0x100), (k_d, 0x100), (k_u, 0x101), (shift_u, 0x101), (ctrl_u, 0x101)):
                    cb(0, msg, ctypes.addressof(ev))
                deadline = time.monotonic() + 1.0
                while time.monotonic() < deadline and not chosen:
                    root.update()
                    time.sleep(0.01)
                self.assertEqual(chosen, ["ctrl+shift"])
            editor.exit()
        finally:
            try:
                root.destroy()
            except tk.TclError:
                pass

    def test_unbound_mouse_drag_and_snipping_overlay_pass_without_interference(self):
        import queue
        from mousechord.engine import DEFAULT, parse
        service = win.Runtime.__new__(win.Runtime)
        service.test = None
        service.closing, service.token = threading.Event(), threading.Event()
        service.status, service.tasks = queue.SimpleQueue(), queue.Queue(12)
        service.status_ready = None
        service.context = service.timer = service.listener = service.route = None
        service.active = True
        service.config = dict(DEFAULT, rules=[["*", "Back", "Tap", "confirm"]])
        service.rebuild()
        self.assertEqual(service.intercepted, {"Back"})
        self.assertFalse(service.has_gestures)
        left_down = win.MouseEvent(win.W.POINT(100, 100), 0, 0, 0, 0)
        move_pt = win.MouseEvent(win.W.POINT(240, 260), 0, 0, 0, 0)
        left_up = win.MouseEvent(win.W.POINT(240, 260), 0, 0, 0, 0)
        with patch.object(service, "button_event") as btn_hook, \
                patch.object(service.engine, "move") as move_fn, \
                patch.object(win, "chain", return_value=0) as chain_fn:
            service.mouse(0, 0x201, ctypes.addressof(left_down))
            service.mouse(0, 0x200, ctypes.addressof(move_pt))
            service.mouse(0, 0x202, ctypes.addressof(left_up))
            self.assertEqual(chain_fn.call_count, 3)
            btn_hook.assert_not_called()
            move_fn.assert_not_called()
        # Even when Left IS bound in a chord, Snipping Tool overlay drags pass through untouched.
        with patch.object(win, "foreground", return_value=99), \
                patch.object(win, "pid", return_value=4444), \
                patch.object(win, "window_exe", return_value="screenclippinghost.exe"):
            service.config = dict(DEFAULT, rules=[["*", "Left", "Chord Back", "keys volumeup"]])
            service.rebuild()
            self.assertFalse(service.button_event("Left", True, left_down))
        # Physical modifiers held on click actions do not trigger 1.8s modifier stall.
        with patch.object(win, "mod_bits", side_effect=AssertionError("click must not wait on modifiers")), \
                patch.object(win, "send") as sent:
            win.play(parse("click Left"), threading.Event())
            self.assertEqual([e.data.mouse.flags for e in sent.call_args.args[0]], [2, 4])

    def test_multiple_triggers_per_button_and_curated_presets(self):
        import copy
        import tkinter as tk
        from types import SimpleNamespace
        from mousechord.editor import Editor
        from mousechord.engine import DEFAULT
        from mousechord.templates import ACTIONS, GROUPS, QUICK_PRESETS
        self.assertGreaterEqual(len(ACTIONS), 80)
        self.assertIn("Screenshots", GROUPS)
        self.assertEqual(GROUPS["Screenshots"]["Snip screen area"], "keys win+shift+s")
        self.assertLessEqual(len(QUICK_PRESETS), 32)
        self.assertNotIn("Type a greeting", ACTIONS)
        self.assertNotIn("Game Bar overlay", ACTIONS)
        self.assertNotIn("Taskbar app 1", ACTIONS)
        for name in QUICK_PRESETS:
            self.assertIn(name, ACTIONS)
        root = tk.Tk()
        try:
            editor = Editor(root, check=True)
            cfg = copy.deepcopy(DEFAULT)
            cfg["rules"] = [["*", "Back", "Tap", "confirm"]]
            editor.shared = editor.config = cfg
            editor.refresh()
            editor.load(0)
            root.update()
            # Changing Trigger from Tap -> Triple switches cleanly to adding Triple alongside Tap.
            editor.set("Trigger", "Triple")
            editor.adapt(SimpleNamespace(widget=editor.fields["Trigger"][1]))
            self.assertIsNone(editor.index)
            editor.script(ACTIONS["Snip screen area"])
            with patch("mousechord.editor.write_config"):
                editor.save()
            self.assertEqual(
                editor.config["rules"],
                [["*", "Back", "Tap", "confirm"], ["*", "Back", "Triple", "keys win+shift+s"]],
            )
            # Adding Hold preserves both Tap and Triple.
            editor.set("Trigger", "Hold")
            editor.adapt(SimpleNamespace(widget=editor.fields["Trigger"][1]))
            editor.script(ACTIONS["Show desktop"])
            with patch("mousechord.editor.write_config"):
                editor.save()
            self.assertEqual(
                editor.config["rules"],
                [["*", "Back", "Tap", "confirm"],
                 ["*", "Back", "Triple", "keys win+shift+s"],
                 ["*", "Back", "Hold", "keys win+d"]],
            )
            # Selecting Tap in Trigger jumps back to editing Row 0 when no edits were made.
            editor.set("Trigger", "Tap")
            editor.adapt(SimpleNamespace(widget=editor.fields["Trigger"][1]))
            self.assertEqual(editor.index, 0)
            # Timing customization: decreasing Hold to 280 ms updates hint & inline link cleanly.
            editor.set("Trigger", "Hold")
            editor.adapt(SimpleNamespace(widget=editor.fields["Trigger"][1]))
            editor.config["hold"] = 280
            editor.adapt()
            self.assertIn("280 ms", editor.timing_link["text"])
            self.assertIn("280 ms", editor.tip)
            # Compact config preview clearly separates Changed vs Normal controls.
            preview_text = editor._format_config_preview("Config 1", editor.config)
            self.assertIn("Changed:", preview_text)
            self.assertIn("Back:", preview_text)
            self.assertIn("Normal (default):", preview_text)
            self.assertIn("Left", preview_text)
            # No hardcoded starter layouts are listed in Configs dialog or dropdown.
            self.assertNotIn("Starter · Everyday starter", editor.config_entries)
            editor.layouts()
            root.update()
            dlg = root.grab_current()
            stack = [dlg]
            lb = None
            while stack:
                item = stack.pop()
                if isinstance(item, tk.Listbox):
                    lb = item
                    break
                stack.extend(item.winfo_children())
            self.assertIsNotNone(lb)
            self.assertEqual(lb.size(), len(editor.saved_configs))
            dlg.destroy()
            # Snappy button inside timing() reduces Hold threshold safely (e.g. 280 ms).
            editor.timing()
            root.update()
            tdlg = root.grab_current()
            snappy = None
            stack = [tdlg]
            while stack:
                item = stack.pop()
                if isinstance(item, tk.Button) and "Snappy" in item["text"]:
                    snappy = item
                    break
                stack.extend(item.winfo_children())
            self.assertIsNotNone(snappy)
            snappy.invoke()
            tdlg.destroy()
            editor.exit()
        finally:
            try:
                root.destroy()
            except tk.TclError:
                pass

    def test_saved_state_badges_auto_config_and_easy_switching(self):
        import tempfile
        import tkinter as tk
        from pathlib import Path
        from mousechord.editor import Editor, next_config_name, read_active_config, read_layouts
        self.assertEqual(next_config_name({}), "Config 1")
        self.assertEqual(next_config_name({"Config 1": {}, "config 2": {}}), "Config 3")
        with tempfile.TemporaryDirectory() as tmp:
            layouts_path = Path(tmp) / "layouts.json"
            state_path = Path(tmp) / "state.json"
            root = tk.Tk()
            try:
                with patch("mousechord.editor.CUSTOM_LAYOUTS", layouts_path), \
                        patch("mousechord.editor.ACTIVE_STATE", state_path), \
                        patch("mousechord.editor.write_config"):
                    editor = Editor(root, check=True)
                    # Starts on empty clean state.
                    self.assertEqual(editor.state_badge["text"], "● New")
                    self.assertEqual(editor.config_badge["text"], "Empty")
                    self.assertEqual(editor.new_cfg_btn["text"], "+ Config 1")
                    # First Save & enable auto-creates "Config 1".
                    editor.choose_button("Back")
                    editor.action_tabs["Shortcut"].invoke()
                    editor.set("Combo", "alt+c")
                    editor.save()
                    self.assertEqual(editor.active_config, "Config 1")
                    self.assertIn("Config 1", read_layouts(layouts_path))
                    self.assertEqual(read_active_config(state_path), "Config 1")
                    self.assertEqual(editor.state_badge["text"], "● Saved")
                    self.assertEqual(editor.config_badge["text"], "✓ Saved")
                    self.assertEqual(editor.new_cfg_btn["text"], "+ Config 2")
                    # Editing current binding immediately flags Unsaved.
                    editor.set("Combo", "alt+x")
                    self.assertEqual(editor.state_badge["text"], "● Unsaved")
                    self.assertEqual(editor.save_button["text"], "Save & enable")
                    # Saving binding updates BOTH bindings.json AND active Config 1 cleanly (no disparity).
                    editor.save()
                    self.assertEqual(editor.state_badge["text"], "● Saved")
                    self.assertFalse(editor.config_dirty())
                    self.assertEqual(editor.config_badge["text"], "✓ Saved")
                    # Fork a separate Config 2 keeping Config 1 at alt+x, then modify Config 2.
                    editor.saved_configs["Config 2"] = editor._clean_profile(editor.config)
                    editor.active_config = "Config 2"
                    editor._save_meta()
                    editor.choose_button("Forward")
                    editor.action_tabs["Shortcut"].invoke()
                    editor.set("Combo", "alt+q")
                    editor.save()
                    self.assertEqual(editor.state_badge["text"], "● Saved")
                    self.assertEqual(editor.config_badge["text"], "✓ Saved")
                    # When everything is saved, picking Config 1 switches without confirmation prompt.
                    with patch.object(editor, "_confirm_save_before_load", wraps=editor._confirm_save_before_load) as check_dirty, \
                            patch("mousechord.editor.messagebox") as mb:
                        editor.config_var.set("★ Config 1")
                        editor._on_pick_config()
                        check_dirty.assert_called_once()
                        mb.assert_not_called()
                    self.assertEqual(editor.active_config, "Config 1")
                    self.assertEqual(editor.config["rules"], [["*", "Back", "Tap", "keys alt+x"]])
                    editor.exit()
            finally:
                try:
                    root.destroy()
                except tk.TclError:
                    pass

    def test_focus_scanner_priorities_uia_and_custom_preset_step(self):
        import threading
        import tkinter as tk
        from tkinter import ttk
        from mousechord import focus, winio
        from mousechord.editor import Editor
        from mousechord.engine import parse
        from mousechord.templates import ACTIONS

        # Query parsing, dash normalization, exe matching, and Meet priority.
        terms = focus.parse_terms("Meet - | Google Meet")
        self.assertEqual(terms, ["meet -", "google meet"])
        self.assertEqual(focus.match_term_index(terms, "Meet \u2013 ms-tntz-ads", "brave.exe"), 0)
        self.assertEqual(focus.match_term_index(terms, "Google Meet", "chrome.exe"), 1)
        self.assertIsNone(focus.match_term_index(terms, "Team Meeting Notes", "chrome.exe"))
        self.assertEqual(focus.match_term_index(["brave"], "Home", "brave.exe"), 0)

        # Joined Meet in a background browser tab beats lobby window and non-browser doc.
        fake_windows = [
            (101, "notepad.exe", "Google Meet notes.txt"),
            (102, "chrome.exe", "Google Meet"),
            (103, "brave.exe", "YouTube"),
        ]
        with patch.object(focus, "_visible_windows", return_value=fake_windows), \
                patch.object(focus, "_scan_and_select_browser_tab", return_value=(103, "Meet - team-sync")) as uia_scan, \
                patch.object(focus, "activate_window") as raise_win:
            hit = focus.focus_target("Meet - | Google Meet")
        self.assertEqual(hit, "Meet - team-sync")
        uia_scan.assert_called_once()
        raise_win.assert_not_called()

        # When Meet is already the active browser tab, <1 ms window match succeeds without UIA.
        fake_active = [(201, "brave.exe", "Meet - team-sync")]
        with patch.object(focus, "_visible_windows", return_value=fake_active), \
                patch.object(focus, "_scan_and_select_browser_tab") as uia_scan, \
                patch.object(focus, "activate_window", return_value=True) as raise_win:
            self.assertEqual(focus.focus_target("Meet - | Google Meet"), "Meet - team-sync")
        uia_scan.assert_not_called()
        raise_win.assert_called_once_with(201)

        with patch.object(focus, "_visible_windows", return_value=fake_active), \
                patch.object(focus, "_scan_and_select_browser_tab", return_value=None):
            with self.assertRaises(RuntimeError):
                focus.focus_target("__missing_target__")

        # Non-destructive real COM UIA scan against visible Windows browsers completes cleanly.
        sentinel = "__mousechord_nonexistent_uia_probe_9a7c__"
        live_windows = focus._visible_windows()
        browsers = focus._order_browsers(live_windows, None)
        self.assertIsNone(focus._scan_and_select_browser_tab(browsers, [sentinel]))

        # winio safe_in_editor + _play dispatch + custom step builder integration.
        action = parse(ACTIONS["Jump to Google Meet"])
        self.assertTrue(winio.safe_in_editor(action))
        with patch("mousechord.winio.focus_target") as run_focus:
            winio._play(action, threading.Event(), [])
        run_focus.assert_called_once_with("Meet - | Google Meet")

        root = tk.Tk()
        try:
            editor = Editor(root, check=True)
            editor.action_kind("Custom")
            editor.add_step()
            root.update()
            dlg = root.grab_current()
            combos = []
            buttons = {}
            stack = [dlg]
            while stack:
                w = stack.pop()
                if isinstance(w, ttk.Combobox):
                    combos.append(w)
                elif isinstance(w, tk.Button):
                    buttons[w["text"]] = w
                stack.extend(w.winfo_children())
            kind_box = next(c for c in combos if "Focus tab or window" in c["values"])
            val_box = next(c for c in combos if c is not kind_box)
            kind_box.set("Focus tab or window")
            kind_box.event_generate("<<ComboboxSelected>>")
            root.update()
            self.assertEqual(val_box.get(), "Meet - | Google Meet")
            buttons["Replace steps"].invoke()
            root.update()
            self.assertEqual(editor.steps.get("1.0", "end-1c").strip(), "focus Meet - | Google Meet")
            editor.exit()
        finally:
            try:
                root.destroy()
            except tk.TclError:
                pass

    def test_audit_ux_discard_shortcuts_and_no_overflow(self):
        import tempfile
        import tkinter as tk
        from pathlib import Path
        from tkinter import ttk
        from mousechord.devices import describe
        from mousechord.editor import CUSTOM_PRESET_LABEL, Editor
        from mousechord.recorder import record

        with tempfile.TemporaryDirectory() as tmp:
            lp, sp = Path(tmp) / "layouts.json", Path(tmp) / "state.json"
            root = tk.Tk()
            try:
                with patch("mousechord.editor.CUSTOM_LAYOUTS", lp), \
                        patch("mousechord.editor.ACTIVE_STATE", sp), \
                        patch("mousechord.editor.write_config"):
                    editor = Editor(root, check=True)
                    # Config bar does not overflow even at minimum 960x632 with a long config name.
                    editor.config_var.set("Very Long Custom Configuration Title")
                    root.geometry("960x632")
                    root.update()
                    hero = editor.config_picker.master.master
                    self.assertLessEqual(editor.new_cfg_btn.winfo_x() + editor.new_cfg_btn.winfo_width(),
                                         hero.winfo_width())
                    # Redundant Configs... scope button is hidden on All mice and visible on device scope.
                    self.assertFalse(editor.reset_button.winfo_manager())
                    mouse = describe(5, "audit-usb-mouse", 10, True)
                    editor.device_list([mouse])
                    editor.switch_scope(mouse.key)
                    root.update()
                    self.assertEqual(editor.reset_button.winfo_manager(), "pack")
                    self.assertEqual(editor.reset_button["text"], "Use shared")
                    editor.switch_scope("")
                    # Save a binding, edit it, and one-click Discard reverts cleanly.
                    editor.choose_button("Back")
                    editor.set("Preset", "Switch apps")
                    editor.script("switch")
                    editor.save()
                    self.assertEqual(str(editor.discard_btn["state"]), "disabled")
                    editor.action_tabs["Shortcut"].invoke()
                    editor.set("Combo", "alt+c")
                    self.assertEqual(str(editor.discard_btn["state"]), "normal")
                    editor.discard_btn.invoke()
                    self.assertEqual(str(editor.discard_btn["state"]), "disabled")
                    self.assertEqual(editor.kind, "Preset")
                    self.assertEqual(editor.val("Preset"), "Switch apps")
                    # + New on a button that already uses Switch apps picks an unused trigger without repeating Switch apps.
                    editor.new()
                    self.assertEqual(editor.val("Trigger"), "Double")
                    self.assertEqual(editor.val("Preset"), CUSTOM_PRESET_LABEL)
                    # Recorder keeps Use recording disabled until steps exist.
                    rec = record(root, lambda v: None)
                    root.update()
                    use_btn = next(w for f in rec.winfo_children() for w in f.winfo_children()
                                   if isinstance(w, ttk.Button) and w["text"] == "Use recording")
                    self.assertIn("disabled", use_btn.state())
                    rec.destroy()
                    editor.exit()
            finally:
                try:
                    root.destroy()
                except tk.TclError:
                    pass
