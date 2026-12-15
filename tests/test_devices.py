"""Device, routing, conflict and search tests without desktop input."""
from unittest import TestCase

from mousechord.bindings import conflicts, keywords, matches, merge, title
from mousechord.devices import describe, identity, mouse_only, raw_edges, Router
from mousechord.engine import DEFAULT, compile_rules, parse
from mousechord.templates import STARTER as STARTER_CONFIG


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
        config = dict(STARTER_CONFIG, devices={b.key:dict(STARTER_CONFIG,rules=[["*", "Back", "Tap", "switch"]])})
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

    def test_unmatched_button_does_not_block_later_device_events(self):
        self.r.hook("Back", True, 0, 0, 0, "*", "")
        self.r.hook("Forward", True, 5, 0, 0, "*", "")
        self.r.raw(1, "Forward", True, 50)
        self.r.hook("Forward", False, 55, 0, 0, "*", "")
        self.r.raw(1, "Forward", False, 56)
        self.r.tick(400)
        self.assertEqual(self.actions, [parse("keys browserforward")])
        self.assertTrue(self.r.missed)
        self.assertEqual(self.passed, [("Back", True, 0)])

    def test_absolute_pointer_motion_does_not_jump_from_origin(self):
        self.r.motion(1, 30000, 30000, absolute=True)
        self.edge(1, 100, "Forward")
        self.r.motion(1, 30010, 30005, absolute=True)
        self.edge(1, 120, "Forward", down=False)
        self.r.tick(500)
        self.assertEqual(self.actions, [parse("keys browserforward")])

    def test_first_absolute_sample_during_press_sets_anchor(self):
        self.edge(1, 100, "Forward")
        self.r.motion(1, 30000, 30000, absolute=True)
        self.edge(1, 120, "Forward", down=False)
        self.r.tick(500)
        self.assertEqual(self.actions, [parse("keys browserforward")])


class Review(TestCase):
    def test_forward_edit_keeps_back(self):
        rows = STARTER_CONFIG["rules"]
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
        rows = STARTER_CONFIG["rules"]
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
        rows = STARTER_CONFIG["rules"]
        proposal = ["*", "Back", "Instant", "confirm"]
        self.assertEqual(conflicts(rows, proposal, 0), [0, 1])
        result, i = merge(rows, proposal, 0, True)
        self.assertEqual(i, 0)
        self.assertEqual(result, [proposal, *rows[2:]])
        compile_rules(dict(DEFAULT, rules=result))


class ComboTests(TestCase):
    def plan(self, config=STARTER_CONFIG):
        from mousechord.bindings import combo_plan
        return combo_plan(config,"Left",[("Forward","keys volumeup"),("Back","keys volumedown")])

    def test_default_pair_adds_without_reset(self):
        data, _, hits = self.plan()
        self.assertFalse(hits)
        self.assertEqual(data["rules"][:-2], STARTER_CONFIG["rules"])
        self.assertEqual(self.plan(data)[0], data)
        self.assertEqual(self.plan(data)[2], [])

    def test_conflicting_instant_reported_before_change(self):
        config = dict(DEFAULT, rules=[["*", "Left", "Instant", "noop"]])
        data, _, hits = self.plan(config)
        self.assertEqual(hits,config["rules"])
        self.assertEqual(len(data["rules"]),2)

    def test_invalid_pair_never_mutates(self):
        from mousechord.bindings import combo_plan
        for pair in ([("Back","noop"),("Back","switch")],[("Left","noop")],[("Back","invalid")]):
            with self.assertRaises(ValueError):
                combo_plan(STARTER_CONFIG,"Left",pair)
        self.assertEqual(len(STARTER_CONFIG["rules"]),9)

    def test_left_click_and_drag_are_native(self):
        from mousechord.engine import Engine
        sent = []
        e = Engine(self.plan()[0],sent.append)
        self.assertFalse(e.event("Left",True,0))
        e.move(900,850)
        e.tick(1000)
        self.assertFalse(e.event("Left",False,1010))
        self.assertFalse(sent)

    def test_repeated_volume_while_held_with_focus_change(self):
        from mousechord.engine import Engine
        sent = []
        e = Engine(self.plan()[0],sent.append)
        e.event("Left",True,0)
        e.cancel(focus=True)
        for i,b in enumerate(("Forward","Forward","Back")):
            self.assertTrue(e.event(b,True,100*i+10))
            self.assertTrue(e.event(b,False,100*i+20))
        self.assertFalse(e.event("Left",False,700))
        e.tick(2000)
        self.assertEqual(sent, [parse("keys volumeup")]*2+[parse("keys volumedown")])
        self.assertFalse(e.down or e.pending or e.swallowed)
        e.event("Back",True,2010)
        e.event("Back",False,2020)
        self.assertEqual(sent[-1],parse("confirm"))

    def test_distinct_profiles_keep_combo_local(self):
        from mousechord.devices import shared_profile
        a,b = describe(1,"one",5,True),describe(2,"two",3,False)
        self.assertIs(shared_profile(STARTER_CONFIG,[a,b]),STARTER_CONFIG)
        self.assertIsNotNone(shared_profile(dict(STARTER_CONFIG,devices={a.key:mouse_only(STARTER_CONFIG)}),[a,b]))
        separate = dict(STARTER_CONFIG,devices={a.key:self.plan()[0]})
        self.assertIsNone(shared_profile(separate,[a,b]))
        self.assertIs(shared_profile(separate,[a]),separate["devices"][a.key])

    def test_recording_origin_independent_of_speed(self):
        from mousechord.engine import unpack
        value = "source Recording\nspeed Instant\ndown alt\nwait 50\ndown tab\nup tab\nup alt"
        self.assertEqual(unpack(value)[:2],("Recording","Instant"))
        self.assertEqual(parse(value),parse("down alt\ndown tab\nup tab\nup alt"))
        self.assertIn("Recording", title(value))
        self.assertEqual(parse("source Custom\nkeys volumeup"),parse("keys volumeup"))
        self.assertRaises(ValueError,parse,"source Bogus\nnoop")

    def test_unmatched_gesture_feedback(self):
        from mousechord.engine import Engine
        sent, hints = [], []
        e = Engine(STARTER_CONFIG,sent.append,hints.append)
        e.event("Forward",True,0)
        e.move(60,0)
        e.event("Forward",False,100)
        self.assertFalse(sent)
        self.assertIn("gesture R",hints[-1])
