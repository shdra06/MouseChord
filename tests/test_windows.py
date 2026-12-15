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
        from mousechord.engine import Engine, DEFAULT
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
        from mousechord.engine import DEFAULT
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
        from mousechord.engine import DEFAULT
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
        from mousechord.engine import DEFAULT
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
