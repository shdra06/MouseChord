import unittest
from mousechord.engine import Engine, DEFAULT, parse, compile_rules, PRESETS
from mousechord.templates import STARTER


class InputTests(unittest.TestCase):
    def setUp(self):
        self.log = []
        self.e = Engine(STARTER, self.log.append)

    def tap(self, button, at):
        self.assertTrue(self.e.event(button, True, at))
        self.assertTrue(self.e.event(button, False, at+10))

    def test_instant_switch(self):
        self.tap("Back", 0)
        self.assertEqual(self.log, [parse("confirm")])

    def test_hold_consumes_tap(self):
        self.e.event("Back", True, 0)
        self.e.tick(479)
        self.assertFalse(self.log)
        self.e.tick(480)
        self.e.event("Back", False, 1300)
        self.assertEqual(self.log, [parse("keys win+tab")])

    def test_single(self):
        self.tap("Forward", 0)
        self.e.tick(269)
        self.assertFalse(self.log)
        self.e.tick(270)
        self.assertEqual(self.log, [parse("keys browserforward")])

    def test_double(self):
        self.tap("Forward", 0)
        self.tap("Forward", 80)
        self.e.tick(400)
        self.assertEqual(self.log, [parse("keys play")])

    def test_triple(self):
        for t in (0, 90, 180):
            self.tap("Forward", t)
        self.e.tick(900)
        self.assertEqual(self.log, [parse("keys mute")])

    def test_wheel_chord(self):
        self.e.event("Forward", True, 0)
        for t in (50, 100):
            self.assertTrue(self.e.event("WheelUp", True, t))
        self.e.event("Forward", False, 200)
        self.e.tick(900)
        self.assertEqual(self.log, [parse("keys volumeup")]*2)

    def test_direction(self):
        self.e.event("Forward", True, 0, 300, 300)
        self.e.move(300, 290)
        self.e.move(300, 200)
        self.e.move(300, 100)
        self.e.event("Forward", False, 600)
        self.assertEqual(self.log, [parse("light 10")])

    def test_unmapped(self):
        self.assertFalse(self.e.event("Left", True, 0))
        self.assertFalse(self.e.event("Left", False, 10))

    def test_cancel(self):
        self.tap("Forward", 0)
        self.e.event("Back", True, 25)
        self.e.cancel()
        self.assertTrue(self.e.event("Back", False, 30))
        self.e.tick(1200)
        self.assertFalse(self.log)

    def test_profile_and_repeat(self):
        cfg = dict(STARTER, rules=STARTER["rules"] + [
            ["editor.exe", "Back", "Repeat", "keys ctrl+z"]])
        e = Engine(cfg, self.log.append)
        e.event("Back", True, 0, app="EDITOR.EXE")
        e.tick(480)
        e.tick(510)
        e.tick(620)
        e.event("Back", False, 630)
        e.tick(800)
        self.assertEqual(self.log, [parse("keys ctrl+z")]*2)

    def test_reverse_release(self):
        e = Engine(dict(DEFAULT, rules=[["*", "Back", "Chord Left", "keys ctrl+c"]]),
                   self.log.append)
        for b, state, t in [("Back", True, 0), ("Left", True, 10),
                            ("Back", False, 20), ("Left", False, 30)]:
            self.assertTrue(e.event(b, state, t))
        self.assertEqual(self.log, [parse("keys ctrl+c")])

    def test_invalid(self):
        for line in ("wait -1", "keys bad", "click X", "light 101", ""):
            with self.assertRaises(ValueError):
                parse(line)
        with self.assertRaises(ValueError):
            compile_rules(dict(STARTER, rules=STARTER["rules"]*2))

    def test_presets(self):
        for script in PRESETS.values():
            self.assertTrue(parse(script))

    def test_instant_mouse(self):
        e = Engine(dict(DEFAULT, rules=[["*", "Back", "Instant", "switch"]]), self.log.append)
        self.assertTrue(e.event("Back", True, 0))
        self.assertEqual(self.log, [parse("switch")])
        self.assertTrue(e.event("Back", False, 5))
        self.assertEqual(len(self.log), 1)

    def test_mixed(self):
        e = Engine(dict(STARTER, rules=STARTER["rules"] + [
            ["*", "ctrl+Back", "Tap", "keys ctrl+t"]]), self.log.append)
        e.event("Back", True, 0, mods="ctrl")
        e.event("Back", False, 50)
        self.assertEqual(self.log, [parse("keys ctrl+t")])

    def test_keyboard_recursion(self):
        for action in ("keys ctrl+j", "down lctrl\ndown j\nup j\nup lctrl"):
            with self.assertRaises(ValueError):
                compile_rules(dict(DEFAULT, rules=[["*", "Key ctrl+j", "Tap", action]]))

    def test_timing(self):
        raw = "down lalt\nwait 80\ndown tab\nwait 20\nup tab\nup lalt"
        self.assertEqual(parse(raw)[1], ("wait", 80))
        self.assertEqual(parse("speed 2x faster\n"+raw)[1], ("wait", 40))
        self.assertEqual(parse("speed Half speed\n"+raw)[1], ("wait", 160))
        self.assertEqual(parse("speed Instant\n"+raw), [
            ("down", 164), ("down", 9), ("up", 9), ("up", 164)])

    def test_unbalanced(self):
        for script in ("down lalt", "up b", "down shift\nopen calc.exe\nup shift"):
            with self.assertRaises(ValueError):
                parse(script)

    def test_template_library(self):
        from mousechord.templates import ACTIONS
        self.assertGreaterEqual(len(ACTIONS), 80)
        for name, script in ACTIONS.items():
            with self.subTest(name=name):
                parse(script)

    def test_starter_layouts(self):
        from mousechord.templates import LAYOUTS
        for name, layout in LAYOUTS.items():
            with self.subTest(layout=name):
                compile_rules(dict(DEFAULT, rules=layout))

    def test_layout_instant_press(self):
        from mousechord.templates import LAYOUTS
        config = dict(DEFAULT, rules=LAYOUTS["Instant app switch"])
        e = Engine(config, self.log.append)
        self.assertTrue(e.event("Back", True, 0))
        self.assertEqual(self.log, [parse("confirm")])
        e.tick(600)
        self.assertTrue(e.event("Back", False, 610))
        self.assertEqual(len(self.log), 1)

    def test_multisegment_gesture(self):
        cfg = dict(DEFAULT, rules=[["*", "Forward", "Gesture UR", "keys ctrl+t"]])
        e = Engine(cfg, self.log.append)
        e.event("Forward", True, 0, 250, 250)
        e.move(250, 150)
        e.move(380, 150)
        e.event("Forward", False, 200)
        self.assertEqual(self.log, [parse("keys ctrl+t")])

    def test_chord_suppresses_pending_hold(self):
        cfg = dict(DEFAULT, rules=[["*", "Forward", "Chord Left", "keys ctrl+t"],
                                   ["*", "Forward", "Hold", "keys ctrl+s"]])
        e = Engine(cfg, self.log.append)
        e.event("Forward", True, 0)
        e.event("Left", True, 10)
        e.event("Left", False, 20)
        e.tick(700)
        e.event("Forward", False, 710)
        self.assertEqual(self.log, [parse("keys ctrl+t")])

    def test_randomized_release_and_cancel(self):
        """Exercise nested presses and cancellations with reproducible input."""
        import random
        from mousechord.engine import BUTTONS, WHEEL
        from mousechord.templates import LAYOUTS
        generator = random.Random(349087)
        for name, layout in LAYOUTS.items():
            with self.subTest(layout=name):
                machine = Engine(dict(DEFAULT, rules=layout), self.log.append)
                held = set()
                t = 0
                for _ in range(50000):
                    t += generator.randint(1, 90)
                    event = generator.choice(BUTTONS + WHEEL + ("move", "cancel", "tick"))
                    if event == "move":
                        machine.move(generator.randrange(1280), generator.randrange(900))
                    elif event == "cancel":
                        machine.cancel()
                    elif event == "tick":
                        machine.tick(t)
                    else:
                        machine.event(event, event not in held, t,
                                      mods=generator.choice(("", "shift", "ctrl")))
                        if event not in WHEEL:
                            held.symmetric_difference_update([event])
                    self.assertTrue(set(machine.down).isdisjoint(machine.swallowed))
                    self.assertTrue(set(machine.down).union(machine.swallowed) <= held)
                for b in held:
                    machine.event(b, False, t+1)
                machine.tick(t+4000)
                self.assertFalse(machine.down or machine.pending or machine.swallowed)

    def test_default_starts_empty_and_coordinate_clicks_parse(self):
        self.assertEqual(DEFAULT["rules"], [])
        self.assertEqual(parse("click Left 450 320"), [("click", ("Left", 450, 320))])
        self.assertEqual(parse("click Middle"), [("click", "Middle")])
        with self.assertRaises(ValueError):
            parse("click Left 99999 0")

    def test_swallowed_button_recovers_on_fresh_press(self):
        self.e.event("Back", True, 0)
        self.e.cancel(focus=True)
        self.assertIn("Back", self.e.swallowed)
        self.assertTrue(self.e.event("Back", True, 50))
        self.assertNotIn("Back", self.e.swallowed)
        self.assertTrue(self.e.event("Back", False, 70))
        self.assertEqual(self.log, [parse("confirm")])

    def test_focus_step_and_google_meet_preset(self):
        from mousechord.bindings import keywords, preview
        from mousechord.templates import ACTIONS, GROUPS, QUICK_PRESETS
        self.assertEqual(parse("focus Meet - | Google Meet"), [("focus", "Meet - | Google Meet")])
        with self.assertRaises(ValueError):
            parse("focus ")
        script = ACTIONS["Jump to Google Meet"]
        self.assertEqual(GROUPS["Switching & windows"]["Jump to Google Meet"], script)
        self.assertIn("Jump to Google Meet", QUICK_PRESETS)
        self.assertIn("meet", keywords(script))
        self.assertIn("browser tab or window", preview(script).lower())
