"""Device, routing, conflict and search tests without desktop input."""
from unittest import TestCase

from mousechord.bindings import conflicts, keywords, matches, merge, title
from mousechord.devices import describe, identity, mouse_only, raw_edges, Router
from mousechord.engine import DEFAULT, compile_rules, parse


class Capabilities(TestCase):
    def test_same_model_different_devices(self):
        path = "HID#VID_1abc&PID_def0#port-A"
        first = describe(11, path, 2, False)
        self.assertEqual(first.controls, ("Left", "Right"))
        self.assertEqual(first.key, identity(path.lower()))
        self.assertNotEqual(first.key, identity(path[:-1]+"B"))
        self.assertNotIn("port", first.caption)

    def test_sparse_buttons_and_horizontal_wheel(self):
        mouse = describe(3, "dev", 5, True, "My Mouse", [12, 2, 1, 6, 2], False)
        self.assertEqual(mouse.controls, ("Left","Right","Button6","Button12","WheelLeft","WheelRight"))
        self.assertIn("4 buttons", mouse.caption)

    def test_mouse_snapshot_is_independent(self):
        rows = [["*", "Key alt+j", "Tap", "noop"], ["*", "Button16", "Chord Button6", "switch"]]
        profile = mouse_only(dict(DEFAULT, rules=rows))
        self.assertEqual(len(profile["rules"]), 1)
        compile_rules(profile)
        profile["rules"][0][-1] = "confirm"
        self.assertEqual(rows[-1][-1], "switch")

    def test_raw_edges(self):
        self.assertEqual(list(raw_edges(0x440, -120, 0x21, 1)),
                         [("Back", True), ("WheelDown", True), ("Button6", True)])
        self.assertEqual(list(raw_edges(0x880, 120, 0, 0x21)),
                         [("Back", False), ("WheelRight", True), ("Button6", False)])
        self.assertEqual(list(raw_edges(0, 0, 0x20, 0x20)), [])

    def test_unknown_button_rejected(self):
        for name in ("Button0", "Button5", "Button65536", "ButtonXYZ"):
            with self.assertRaises(ValueError):
                compile_rules(dict(DEFAULT, rules=[["*", name, "Tap", "switch"]]))


class Routing(TestCase):
    def setUp(self):
        self.actions, self.passed = [], []
        a, b = (describe(i, str(i), 5, True) for i in (1, 2))
        config = dict(DEFAULT, devices={b.key:dict(DEFAULT,rules=[["*", "Back", "Tap", "switch"]])})
        self.r = Router(config, [a,b], self.actions.append, lambda *args: self.passed.append(args))

    def edge(self, h, t, b="Back", down=True, early=False):
        if early:
            self.r.raw(h, b, down, t)
        self.assertTrue(self.r.hook(b, down, t, 0, 0, "*", ""))
        if not early:
            self.r.raw(h, b, down, t)

    def test_interleaved_devices(self):
        self.edge(1, 0)
        self.edge(2, 1, early=True)
        self.edge(2, 2, down=False)
        self.edge(1, 3, down=False)
        self.assertEqual(self.actions, [parse("switch"), parse("confirm")])
        self.assertFalse(self.r.busy())

    def test_native_passthrough(self):
        self.edge(2, 0, "Forward")
        self.edge(2, 1, "Forward", False)
        self.assertEqual(self.passed, [("Forward", True, 0), ("Forward", False, 0)])
        self.assertFalse(self.r.hook("Right", True, 100, 0, 0, "*", ""))

    def test_no_cross_device_gestures(self):
        self.edge(1, 0, "Forward")
        self.r.motion(2, 0, -60)
        self.edge(1, 40, "Forward", False)
        self.r.tick(1000)
        self.assertEqual(self.actions, [parse("keys browserforward")])
        self.edge(1, 1100, "Forward")
        self.r.motion(1, 0, -60)
        self.edge(1, 1200, "Forward", False)
        self.assertEqual(self.actions[-1], parse("light 10"))

    def test_other_wheel_never_completes_chord(self):
        self.edge(1, 0, "Forward")
        self.edge(2, 1, "WheelUp")
        self.assertFalse(self.actions)
        self.edge(1, 2, "WheelUp")
        self.edge(1, 3, "Forward", False)
        self.assertEqual(self.actions, [parse("keys volumeup")])

    def test_missing_release_clears_held_action(self):
        self.edge(1, 0)
        self.r.hook("Back", False, 20, 0, 0, "*", "")
        self.r.tick(120)
        self.r.tick(1000)
        self.assertFalse(self.r.busy())
        self.assertFalse(self.actions)

    def test_chord_during_packet_delay(self):
        self.r.hook("Forward", True, 5, 0, 0, "*", "")
        self.assertTrue(self.r.hook("WheelUp", True, 6, 0, 0, "*", ""))
        self.r.raw(1, "Forward", True, 7)
        self.r.raw(1, "WheelUp", True, 8)
        self.assertEqual(self.actions, [parse("keys volumeup")])

    def test_missing_packet_never_guesses_mouse(self):
        self.r.hook("Back", True, 0, 0, 0, "*", "")
        self.r.raw(99, "Back", True, 1)
        self.r.tick(90)
        self.assertTrue(self.r.missed)
        self.r.cancel(stop=True)
        self.assertFalse(self.actions)
        self.assertEqual(self.passed, [("Back", True, 0), ("Back", False, 0)])


class Review(TestCase):
    def test_forward_edit_keeps_back(self):
        rows = DEFAULT["rules"]
        proposed = ["*", "Forward", "Tap", "switch"]
        self.assertEqual(conflicts(rows, proposed, 0), [2])
        with self.assertRaises(ValueError):
            merge(rows, proposed, 0)
        result, index = merge(rows, proposed, 0, replace=True)
        self.assertEqual(index, 2)
        self.assertEqual(result[0], rows[0])
        self.assertEqual(result[2], proposed)
        self.assertEqual(result[3:], rows[3:])
        compile_rules(dict(DEFAULT, rules=result))

    def test_instant_replaces_all_competing_triggers(self):
        rows = DEFAULT["rules"]
        result, i = merge(rows, ["*", "Forward", "Instant", "switch"], None, replace=True)
        self.assertEqual(i, 2)
        self.assertEqual(len(result), 3)
        compile_rules(dict(DEFAULT, rules=result))

    def test_scope_and_timing(self):
        rows = [["Chrome.exe", "Back", "Hold", "switch"]]
        self.assertFalse(conflicts(rows, ["*", "Back", "Hold", "switch"]))
        self.assertEqual(conflicts(rows, ["chrome.exe", "Back", "Repeat", "switch"]), [0])
        self.assertFalse(conflicts(rows, ["chrome.exe", "Back", "Hold", "switch"], 0))

    def test_keyboard_alias(self):
        rows = [["*", "Key alt+ctrl+j", "Tap", "switch"]]
        self.assertEqual(conflicts(rows, ["*", "Key ctrl+alt+j", "Tap", "noop"]), [0])

    def test_search(self):
        self.assertTrue(matches("Tab alt + enter", keywords("confirm")))
        self.assertTrue(matches("ctrl shift t", "keys ctrl+shift+t"))
        self.assertTrue(matches("brightness up", keywords("light 10")))
        self.assertFalse(matches("brightness up", keywords("light -10")))
        self.assertEqual(title("speed Instant\nswitch"), "Switch apps")

    def test_instant_from_existing_tap_reviews_entire_button(self):
        rows = DEFAULT["rules"]
        proposal = ["*", "Back", "Instant", "confirm"]
        self.assertEqual(conflicts(rows, proposal, 0), [0, 1])
        result, i = merge(rows, proposal, 0, True)
        self.assertEqual(i, 0)
        self.assertEqual(result, [proposal, *rows[2:]])
        compile_rules(dict(DEFAULT, rules=result))
