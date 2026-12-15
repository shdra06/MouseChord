"""Pure input state machine. All times are monotonic milliseconds."""
from dataclasses import dataclass
import re

BUTTONS = ("Back", "Forward", "Middle", "Left", "Right")
WHEEL = ("WheelUp", "WheelDown", "WheelLeft", "WheelRight")
TAPS = ("Tap", "Double", "Triple")
MODES = (*TAPS, "Hold", "Repeat", "Chord", "Gesture", "Instant")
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
    "Previous tab": "keys ctrl+shift+tab",
    "Snap left": "keys win+left", "Snap right": "keys win+right",
    "Zoom in": "keys ctrl+plus", "Zoom out": "keys ctrl+minus",
    "Back in browser": "keys browserback", "Forward in browser": "keys browserforward",
    "Volume up": "keys volumeup", "Volume down": "keys volumedown",
    "Mute": "keys mute", "Play / pause": "keys play",
    "Next track": "keys next", "Previous track": "keys prev",
    "Brighter": "light 10", "Dimmer": "light -10",
    "Open calculator": "open calc.exe", "Disable": "noop",
}
DEFAULT = {
    "gap": 260, "hold": 480, "step": 48, "rate": 140,
    "rules": [],
}

VK = {chr(i).lower(): i for i in [*range(48, 58), *range(65, 91)]}
VK.update({f"f{i}": 111+i for i in range(1, 25)})
VK.update(ctrl=17, shift=16, alt=18, win=91, tab=9, enter=13, space=32,
          esc=27, backspace=8, delete=46, insert=45, home=36, end=35,
          pageup=33, pagedown=34, left=37, up=38, right=39, down=40,
          browserback=166, browserforward=167, mute=173, volumedown=174,
          volumeup=175, next=176, prev=177, play=179, minus=189, plus=187)


VK.update(lctrl=162, rctrl=163, lshift=160, rshift=161, lalt=164, ralt=165,
          rwin=92, capslock=20, printscreen=44, scrolllock=145, numlock=144,
          apps=93, pause=19, clear=12, sleep=95, oem102=226,
          browserrefresh=168, browserstop=169, browsersearch=170, browserfavorites=171,
          browserhome=172, stop=178, launchmail=180, launchmedia=181,
          launchapp1=182, launchapp2=183,
          comma=188, period=190, slash=191, quote=222,
          semicolon=186, backtick=192, lbracket=219, rbracket=221, backslash=220,
          multiply=106, add=107, subtract=109, decimal=110, divide=111)
VK.update({f"num{i}": 96+i for i in range(10)})
MOD_BITS = {18: 1, 164: 1, 165: 1, 17: 2, 162: 2, 163: 2, 16: 4, 160: 4,
            161: 4, 91: 8, 92: 8}
SPEEDS = {"Recorded": 1, "Instant": 0, "2x faster": 0.5, "Half speed": 2}


def unpack(script):
    """Action kind and playback timing are independent of the trigger."""
    kind = None
    if script.startswith("source "):
        line, _, script = script.partition("\n")
        kind = line[7:]
        if kind not in ("Custom", "Recording"):
            raise ValueError("Choose Custom or Recording for the action source.")
    speed = "Recorded"
    if script.startswith("speed "):
        line, _, script = script.partition("\n")
        speed = line[6:]
        if speed not in SPEEDS:
            raise ValueError("Choose a playback speed.")
    return kind, speed, script


def parse(script):
    steps = []
    held = set()
    _, speed, script = unpack(script.strip())
    factor = SPEEDS[speed]
    for line in script.strip().splitlines():
        if not line.strip():
            continue
        cmd, _, arg = line.strip().partition(" ")
        arg = arg.strip()
        if held and cmd not in ("down", "up", "wait", "click"):
            raise ValueError("Release held keys before the next action.")
        if cmd in ("down", "up"):
            if arg not in VK:
                raise ValueError("Unknown key: " + arg)
            arg = VK[arg]
            if cmd == "down":
                held.add(arg)
            elif arg not in held:
                raise ValueError("Key release without a press")
            else:
                held.remove(arg)
        elif cmd == "keys":
            names = arg.lower().split("+")
            if len(names) > 8 or not all(n in VK for n in names):
                raise ValueError("Unknown shortcut: " + arg)
            arg = [VK[n] for n in names]
        elif cmd in ("wait", "light"):
            arg = int(arg)
            if not ((0 <= arg <= 10000) if cmd == "wait" else (-100 <= arg <= 100)):
                raise ValueError("Out of range: " + line)
            if cmd == "wait":
                arg = round(arg * factor)
                if not arg:
                    continue
        elif cmd == "click":
            parts = arg.split()
            if len(parts) == 1 and parts[0] in BUTTONS + WHEEL:
                arg = parts[0]
            elif len(parts) == 3 and parts[0] in BUTTONS:
                x, y = int(parts[1]), int(parts[2])
                if not (-32768 <= x <= 32767 and -32768 <= y <= 32767):
                    raise ValueError("Out of range: " + line)
                arg = (parts[0], x, y)
            else:
                raise ValueError("Invalid step: " + line)
        elif cmd in ("open", "text", "focus") and 0 < len(arg) <= 1024:
            pass
        elif cmd in ("noop", "switch", "confirm") and not arg:
            pass
        else:
            raise ValueError("Invalid step: " + line)
        steps.append((cmd, arg))
    if held:
        raise ValueError("Missing key release. Every down needs a matching up.")
    if not 1 <= len(steps) <= 200:
        raise ValueError("Enter 1 to 200 action steps.")
    return steps


MODS = {"alt": 1, "ctrl": 2, "shift": 4, "win": 8}
PANIC = (3, VK["f8"])


def shortcut(value):
    parts = value.strip().lower().split("+")
    mods = parts[:-1]
    if (not mods or len(set(mods)) != len(mods) or
            any(m not in MODS for m in mods) or
            parts[-1] not in VK or VK[parts[-1]] in MOD_BITS or parts[-1] == "f12"):
        raise ValueError("Use a modifier and one key, e.g. ctrl+shift+j (F12 reserved).")
    pair = (sum(MODS[m] for m in mods), VK[parts[-1]])
    if pair in (PANIC, (1, 9), (3, 46)):
        raise ValueError("Reserved shortcut")
    return pair


def keyboard_rules(config):
    result = {}
    for app, button, mode, script in config["rules"]:
        if button.startswith("Key "):
            pair = shortcut(button[4:])
            if app != "*" or mode != "Tap":
                raise ValueError("Keyboard triggers are global and use Tap.")
            if pair in result:
                raise ValueError(f"{button[4:]} already has a global action. Choose another shortcut.")
            result[pair] = parse(script)
    # Avoid sending output back into a registered trigger.
    for _, _, _, script in config["rules"]:
        held = set()
        for command, arg in parse(script):
            if command == "up":
                held.remove(arg)
            elif command in ("keys", "down"):
                if command == "keys":
                    held.clear()
                for code in (arg if command == "keys" else [arg]):
                    held.add(code)
                    mask = 0
                    for key in held:
                        mask |= MOD_BITS.get(key, 0)
                    if (mask, code) in result or (mask, code) == PANIC:
                        raise ValueError("An output would trigger a registered shortcut.")
                if command == "keys":
                    held.clear()
    return result


def is_button(value):
    return value in BUTTONS or bool(re.fullmatch(r"Button[1-9][0-9]{0,4}", value)
                                    and 6 <= int(value[6:]) <= 65535)


def compile_rules(config):
    keyboard_rules(config)
    for key, lo, hi in (("gap", 100, 900), ("hold", 150, 3000),
                        ("step", 12, 300), ("rate", 60, 2000)):
        if not lo <= config[key] <= hi:
            raise ValueError(f"{key} must be between {lo} and {hi}")
    profiles = {}
    for app, button, mode, script in config["rules"]:
        if app != "*" and not re.fullmatch(r'[^/\\*?]+\.exe', app.lower()):
            raise ValueError("Use * or a process name such as chrome.exe")
        if button.startswith("Key "):
            continue
        parts = button.split("+")
        base = parts[-1]
        if (any(key not in MODS for key in parts[:-1]) or
                parts[:-1] != [key for key in MODS if key in parts[:-1]]):
            raise ValueError("Invalid modifiers")
        if not is_button(base) and base not in WHEEL:
            raise ValueError("Unknown button")
        if base in WHEEL and mode != "Tap":
            raise ValueError("For wheel inputs choose Tap or use a button + wheel chord.")
        if mode != "Instant" and mode not in MODES[:5] and not re.fullmatch("Gesture [UDLR]{1,12}", mode):
            second = mode.removeprefix("Chord ")
            if not mode.startswith("Chord ") or second == base or not (is_button(second) or second in WHEEL):
                raise ValueError("Choose a second button or enter a path like URD.")
        rules = profiles.setdefault(app.lower(), {}).setdefault(button, {})
        if mode in rules:
            raise ValueError(f"{button} · {mode} is already assigned for {app}. Edit its existing row or choose another trigger.")
        rules[mode] = parse(script)
        if "Instant" in rules and len(rules) != 1:
            raise ValueError("Instant fires on press. Remove other triggers for this button first.")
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


def extend_path(path, dx, dy, step):
    """Use the same distance and direction rules in the editor and live hook."""
    if max(abs(dx), abs(dy)) < step:
        return None
    d = ("R" if dx > 0 else "L") if abs(dx) > abs(dy) else ("D" if dy > 0 else "U")
    return path if path.endswith(d) or len(path) > 12 else path+d


class Engine:
    def __init__(self, config, send, notice=None):
        self.trace = None
        self.c = config
        self.profiles = compile_rules(config)
        self.send, self.notice = send, notice
        self.transparent = set()
        for b in ("Left", "Right"):
            groups = [r for profile in self.profiles.values()
                      for key, r in profile.items() if key.split("+")[-1] == b]
            if groups and all(k.startswith("Chord ") for r in groups for k in r):
                self.transparent.add(b)
        self.down = {}
        self.pending = {}
        self.swallowed = set()

    def cancel(self, focus=False):
        # A native click often focuses another window before the second button.
        # Keep only transparent, global leaders, never an app's pending action.
        for b, p in list(self.down.items()):
            if b in self.transparent:
                if focus and any(r is p.rules for r in self.profiles.get("*", {}).values()):
                    continue
            else:
                self.swallowed.add(b)
            del self.down[b]
        self.pending.clear()

    def fire(self, rules, mode):
        if self.trace:
            self.trace.fired(rules, mode)
        self.send(rules[mode])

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
                    self.fire(p.rules, "Repeat" if p.repeating else "Hold")

    def taps(self, b, count, rules):
        while count:
            for n in range(count, 0, -1):
                if TAPS[n-1] in rules:
                    self.fire(rules, TAPS[n-1])
                    count -= n
                    break
            else:
                if self.trace:
                    self.trace.log("Fallback", b, "No matching tap. " +
                                   ("Use the original click." if b in BUTTONS else "No native replay for numbered buttons."))
                if b in BUTTONS:
                    self.send([("click", b)])
                count -= 1

    def move(self, x, y):
        for b, p in self.down.items():
            if p.used or not any(k.startswith("Gesture ") for k in p.rules):
                continue
            path = extend_path(p.path, x-p.x, y-p.y, self.c["step"])
            if path is None:
                continue
            if self.trace and path != p.path:
                self.trace.log("Gesture", f"{b} · {path}", "Recognized movement. Release to finish.")
            if self.notice and path != p.path:
                self.notice(f"{b} · Gesture {path} · release to run")
            p.path, p.x, p.y = path, x, y

    def event(self, b, pressed, now, x=0, y=0, app="*", mods=""):
        self.tick(now)
        if not pressed:
            if b in self.swallowed:
                self.swallowed.remove(b)
                return True
            p = self.down.pop(b, None)
            if p is None:
                return False
            if b in self.transparent:
                if self.trace and not p.used:
                    self.trace.log("Native", b, "No second button pressed. Normal click or drag.")
                return False
            if p.used:
                return True
            if p.path:
                action = p.rules.get("Gesture " + p.path)
                if action:
                    self.fire(p.rules, "Gesture " + p.path)
                elif self.trace:
                    paths = ", ".join(k[8:] for k in p.rules if k.startswith("Gesture "))
                    self.trace.log("Skipped", b+" · "+p.path, f"No matching gesture. Available paths {paths}.")
                elif self.notice:
                    self.notice(f"{b} · No action for gesture {p.path}. Check the path or Timing.")
                return True
            if self.trace:
                elapsed = now - (p.due-self.c["hold"])
                if "Hold" in p.rules or "Repeat" in p.rules:
                    self.trace.log("Timing", b, f"Released at {elapsed} ms. Hold needs {self.c['hold']} ms.")
                if any(k.startswith("Gesture ") for k in p.rules):
                    self.trace.log("Timing", b, f"Movement below the {self.c['step']} gesture step. Checking taps.")
            count = 1 + self.pending.pop(b, (0, 0, None))[1]
            if any(k in p.rules for k in TAPS[count:]):
                self.pending[b] = (now + self.c["gap"], count, p.rules)
                if self.trace:
                    self.trace.log("Waiting", b, f"{count} click(s). Waiting {self.c['gap']} ms for another press.")
            else:
                self.taps(b, count, p.rules)
            return True

        if b in self.swallowed:
            # A fresh press means Windows dropped the earlier release (e.g. over UAC/elevated window).
            self.swallowed.discard(b)
        if b in self.down:
            return True
        for p in reversed(self.down.values()):
            action = p.rules.get("Chord " + b)
            if action:
                p.used, p.repeating = True, False
                if b not in WHEEL:
                    self.swallowed.add(b)
                self.fire(p.rules, "Chord " + b)
                return True
        local = self.profiles.get(app.lower(), {})
        glob = self.profiles.get("*", {})
        key = mods + "+" + b if mods else b
        rules = local.get(key) or glob.get(key)
        if not rules and mods:
            rules = local.get(b) or glob.get(b)
        if self.trace:
            self.trace.choose(b, mods, app, rules)
        if b in self.pending and self.pending[b][2] is not rules:
            del self.pending[b]
        if not rules:
            if self.notice and (b in ("Forward", "Back") or b.startswith("Button")):
                self.notice(f"{b} · No matching binding. Check the mouse profile and app.")
            return False
        if "Instant" in rules:
            self.swallowed.add(b)
            self.fire(rules, "Instant")
        elif b in WHEEL:
            self.fire(rules, "Tap")
        else:
            self.down[b] = Press(rules, x, y, now+self.c["hold"])
            if b in self.transparent:
                return False
        return True
