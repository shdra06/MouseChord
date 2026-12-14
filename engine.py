"""Pure input state machine. All times are monotonic milliseconds."""
from dataclasses import dataclass
import re

BUTTONS = ("Back", "Forward", "Middle", "Left", "Right")
WHEEL = ("WheelUp", "WheelDown", "WheelLeft", "WheelRight")
TAPS = ("Tap", "Double", "Triple")
MODES = (*TAPS, "Hold", "Repeat", "Chord", "Gesture")
PRESETS = {
    "Switch apps": "switch",
    "Switch + guarded Enter": "confirm",
    "Previous app (reverse)": "keys alt+shift+tab",
    "Task view": "keys win+tab",
    "Show desktop": "keys win+d",
    "Next desktop": "keys ctrl+win+right",
    "Previous desktop": "keys ctrl+win+left",
    "Screenshot": "keys win+shift+s",
    "Copy": "keys ctrl+c", "Paste": "keys ctrl+v", "Undo": "keys ctrl+z",
    "New tab": "keys ctrl+t", "Reopen tab": "keys ctrl+shift+t",
    "Close tab": "keys ctrl+w", "Next tab": "keys ctrl+tab",
    "Back in browser": "keys browserback", "Forward in browser": "keys browserforward",
    "Volume up": "keys volumeup", "Volume down": "keys volumedown",
    "Mute": "keys mute", "Play / pause": "keys play",
    "Next track": "keys next", "Previous track": "keys prev",
    "Brighter": "light 10", "Dimmer": "light -10",
    "Open calculator": "open calc.exe", "Disable": "noop",
}
DEFAULT = {
    "gap": 260, "hold": 480, "step": 48, "rate": 140,
    "rules": [
        ["*", "Back", "Tap", "switch"],
        ["*", "Back", "Hold", "keys win+tab"],
        ["*", "Forward", "Tap", "keys browserforward"],
        ["*", "Forward", "Double", "keys play"],
        ["*", "Forward", "Triple", "keys mute"],
        ["*", "Forward", "Chord WheelUp", "keys volumeup"],
        ["*", "Forward", "Chord WheelDown", "keys volumedown"],
        ["*", "Forward", "Gesture U", "light 10"],
        ["*", "Forward", "Gesture D", "light -10"],
    ],
}

VK = {chr(i).lower(): i for i in [*range(48, 58), *range(65, 91)]}
VK.update({f"f{i}": 111+i for i in range(1, 25)})
VK.update(ctrl=17, shift=16, alt=18, win=91, tab=9, enter=13, space=32,
          esc=27, backspace=8, delete=46, insert=45, home=36, end=35,
          pageup=33, pagedown=34, left=37, up=38, right=39, down=40,
          browserback=166, browserforward=167, mute=173, volumedown=174,
          volumeup=175, next=176, prev=177, play=179, minus=189, plus=187)


def parse(script):
    steps = []
    for line in script.strip().splitlines():
        if not line.strip():
            continue
        cmd, _, arg = line.strip().partition(" ")
        arg = arg.strip()
        if cmd == "keys":
            names = arg.lower().split("+")
            if len(names) > 8 or not all(n in VK for n in names):
                raise ValueError("Unknown shortcut: " + arg)
            arg = [VK[n] for n in names]
        elif cmd in ("wait", "light"):
            arg = int(arg)
            if not ((0 <= arg <= 10000) if cmd == "wait" else (-100 <= arg <= 100)):
                raise ValueError("Out of range: " + line)
        elif cmd == "click" and arg in BUTTONS + WHEEL:
            pass
        elif cmd in ("open", "text") and 0 < len(arg) <= 1024:
            pass
        elif cmd in ("noop", "switch", "confirm") and not arg:
            pass
        else:
            raise ValueError("Invalid step: " + line)
        steps.append((cmd, arg))
    if not 1 <= len(steps) <= 200:
        raise ValueError("Enter 1 to 200 action steps.")
    return steps


def compile_rules(config):
    for key, lo, hi in (("gap", 100, 900), ("hold", 150, 3000),
                        ("step", 12, 300), ("rate", 60, 2000)):
        if not lo <= config[key] <= hi:
            raise ValueError(f"{key} must be between {lo} and {hi}")
    profiles = {}
    for app, button, mode, script in config["rules"]:
        if app != "*" and not re.fullmatch(r'[^/\\*?]+\.exe', app.lower()):
            raise ValueError("Use * or a process name such as chrome.exe")
        if button not in BUTTONS + WHEEL:
            raise ValueError("Unknown button")
        if button in WHEEL and mode != "Tap":
            raise ValueError("For wheel inputs choose Tap or use a button + wheel chord.")
        if mode not in MODES[:5] and not re.fullmatch("Gesture [UDLR]{1,12}", mode):
            if mode not in ["Chord " + x for x in BUTTONS + WHEEL if x != button]:
                raise ValueError("Choose a second button or enter a path like URD.")
        rules = profiles.setdefault(app.lower(), {}).setdefault(button, {})
        if mode in rules:
            raise ValueError("Duplicate binding")
        rules[mode] = parse(script)
        if "Repeat" in rules and "Hold" in rules:
            raise ValueError("Choose Hold or Repeat per button, not both.")
    return profiles


@dataclass
class Press:
    rules: dict
    x: int
    y: int
    due: int
    path: str = ""
    used: bool = False
    repeating: bool = False


class Engine:
    def __init__(self, config, send):
        self.c = config
        self.profiles = compile_rules(config)
        self.send = send
        self.down = {}
        self.pending = {}
        self.swallowed = set()

    def cancel(self):
        self.swallowed.update(self.down)
        self.down.clear()
        self.pending.clear()

    def tick(self, now):
        for b, (due, count, rules) in list(self.pending.items()):
            if now >= due:
                del self.pending[b]
                self.taps(b, count, rules)
        for p in self.down.values():
            if now >= p.due and not p.path and (not p.used or p.repeating):
                action = p.rules.get("Repeat") or p.rules.get("Hold")
                if action:
                    p.used = True
                    p.repeating = "Repeat" in p.rules
                    p.due = now + self.c["rate"]
                    self.send(action)

    def taps(self, b, count, rules):
        while count:
            for n in range(count, 0, -1):
                if TAPS[n-1] in rules:
                    self.send(rules[TAPS[n-1]])
                    count -= n
                    break
            else:
                self.send([("click", b)])
                count -= 1

    def move(self, x, y):
        for p in self.down.values():
            if p.used or not any(k.startswith("Gesture ") for k in p.rules):
                continue
            dx, dy = x-p.x, y-p.y
            if max(abs(dx), abs(dy)) < self.c["step"]:
                continue
            d = ("R" if dx > 0 else "L") if abs(dx) > abs(dy) else ("D" if dy > 0 else "U")
            if not p.path.endswith(d) and len(p.path) <= 12:
                p.path += d
            p.x, p.y = x, y

    def event(self, b, pressed, now, x=0, y=0, app="*"):
        self.tick(now)
        if not pressed:
            if b in self.swallowed:
                self.swallowed.remove(b)
                return True
            p = self.down.pop(b, None)
            if p is None:
                return False
            if p.used:
                return True
            if p.path:
                action = p.rules.get("Gesture " + p.path)
                if action:
                    self.send(action)
                return True
            count = 1 + self.pending.pop(b, (0, 0, None))[1]
            if any(k in p.rules for k in TAPS[count:]):
                self.pending[b] = (now + self.c["gap"], count, p.rules)
            else:
                self.taps(b, count, p.rules)
            return True

        if b in self.down or b in self.swallowed:
            return True
        for p in reversed(self.down.values()):
            action = p.rules.get("Chord " + b)
            if action:
                p.used, p.repeating = True, False
                if b not in WHEEL:
                    self.swallowed.add(b)
                self.send(action)
                return True
        rules = self.profiles.get(app.lower(), {}).get(b, self.profiles.get("*", {}).get(b))
        if b in self.pending and self.pending[b][2] is not rules:
            del self.pending[b]
        if not rules:
            return False
        if b in WHEEL:
            self.send(rules["Tap"])
        else:
            self.down[b] = Press(rules, x, y, now+self.c["hold"])
        return True
