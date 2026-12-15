"""Exercise exactly the decision events shown in the tester."""
import unittest

from mousechord.bindings import combo_plan
from mousechord.devices import describe
from mousechord.diagnostics import TestSession as Session, action_name
from mousechord.engine import Engine, parse
from mousechord.templates import STARTER as DEFAULT


class TraceTests(unittest.TestCase):
    def setUp(self):
        self.session = Session()
        self.outputs = []
        self.bind(DEFAULT)

    def bind(self,config):
        self.e = Engine(config,self.outputs.append)
        self.session.bind(self.e,"Shared")

    def events(self,stage):
        return [row for row in self.session.events if row.stage == stage]

    def tap(self,b,t,app="*",mods=""):
        self.e.event(b,True,t,app=app,mods=mods)
        self.e.event(b,False,t+10)

    def test_combo_repeated_without_extra_left_tap(self):
        cfg, _, _ = combo_plan(DEFAULT,"Left",[("Forward","keys volumeup"),("Back","keys volumedown")])
        self.bind(cfg)
        self.e.event("Left",True,1)
        self.tap("Forward",10)
        self.tap("Back",50)
        self.e.event("Left",False,90)
        self.assertEqual(self.outputs,[parse("keys volumeup"),parse("keys volumedown")])
        self.assertEqual([e.subject for e in self.events("Would run")],
                         ["Left · Chord Forward","Left · Chord Back"])
        self.assertIn("Volume down",self.events("Would run")[-1].detail)

    def test_tap_delay(self):
        self.tap("Forward",20)
        self.e.tick(289)
        self.assertIn("260 ms",self.events("Waiting")[0].detail)
        self.assertFalse(self.events("Would run"))
        self.e.tick(290)
        self.assertIn("Forward in browser",self.events("Would run")[0].detail)

    def test_multi_click_resolution(self):
        self.tap("Forward",0)
        self.tap("Forward",60)
        self.tap("Forward",120)
        self.assertEqual(len(self.events("Would run")),1)
        self.assertEqual(self.events("Would run")[0].subject,"Forward · Triple")

    def test_timing_and_holds(self):
        self.tap("Back",0)
        self.assertIn("10 ms",self.events("Timing")[0].detail)
        self.e.event("Back",True,45)
        self.e.tick(525)
        self.e.event("Back",False,540)
        self.assertEqual(self.events("Would run")[-1].subject,"Back · Hold")

    def test_gesture_and_near_miss(self):
        self.e.event("Forward",True,0)
        self.e.move(10,40)
        self.e.event("Forward",False,100)
        self.assertIn("48",self.events("Timing")[0].detail)
        self.e.tick(500)
        self.e.event("Forward",True,700)
        self.e.move(50,10)
        self.e.event("Forward",False,800)
        self.assertIn("U, D",self.events("Skipped")[0].detail)
        self.e.event("Forward",True,900)
        self.e.move(0,-79)
        self.e.event("Forward",False,1000)
        self.assertEqual(self.events("Would run")[-1].subject,"Forward · Gesture U")
        self.assertEqual(self.outputs[-1],parse("light 10"))

    def test_scope_and_modifiers(self):
        self.bind(dict(DEFAULT,rules=[["chrome.exe","ctrl+Back","Tap","keys ctrl+c"],
                                      ["*","Back","Tap","switch"]]))
        self.tap("Back",0,app="chrome.exe",mods="ctrl")
        self.tap("Back",50,app="code.exe",mods="ctrl")
        self.assertIn("chrome.exe",self.events("Would run")[0].detail)
        self.assertIn("using Back",self.events("Rules")[1].detail)
        self.assertEqual(self.outputs,[parse("keys ctrl+c"),parse("switch")])

    def test_no_match_explains_required_context(self):
        self.bind(dict(DEFAULT,rules=[["chrome.exe","ctrl+Back","Tap","noop"]]))
        self.tap("Back",0)
        self.assertIn("ctrl+Back in chrome.exe",self.events("Unbound")[0].detail)
        self.assertFalse(self.outputs)

    def test_motion_is_visible_without_a_binding(self):
        self.session.input("Middle",True,5,100,100,"*","shift")
        self.session.motion(200,100,50)
        self.session.motion(200,20,80)
        self.session.input("Middle",False,205,200,20,"*","")
        self.assertIn("200 ms",self.events("Up")[0].detail)
        self.assertIn("RU",self.events("Up")[0].detail)
        self.assertIn("shift+Middle",self.events("Down")[0].subject)
        self.assertFalse(self.session.down)

    def test_wheel_and_extra_buttons(self):
        self.session.live = True
        self.bind(dict(DEFAULT,rules=[["*","Button8","Instant","switch"],["*","WheelDown","Tap","keys mute"]]))
        self.tap("Button8",0)
        self.e.event("WheelDown",True,100)
        self.assertEqual([e.subject for e in self.events("Matched")],["Button8 · Instant","WheelDown · Tap"])

    def test_no_text_or_launcher_payload(self):
        from mousechord.templates import ACTIONS
        for script in ("text private message", "open C:/private",
                       "focus private secret tab", "source Custom\nkeys ctrl+a\ntext private"):
            self.assertNotIn("private", action_name(script))
        self.assertEqual(action_name(ACTIONS["Jump to Google Meet"]), "Jump to Google Meet")

    def test_session_is_bounded_and_contains_no_device_path(self):
        m = describe(4,"private-usb-path",8,True)
        self.session.hardware(m,"Button6",True,True)
        self.assertNotIn("private",self.session.device)
        self.assertIn("custom",self.session.device)
        self.session.input("Button6",True,0,0,0,"*","")
        for t in range(2000):
            self.session.motion(t,0,t*20)
            self.session.emit("Waiting","Forward","Test")
        self.assertLessEqual(len(self.session.events),512)
        self.assertLessEqual(len(self.session.trail),360)
