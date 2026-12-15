"""In-memory input diagnostics. No files, window titles or typed text."""
from collections import deque
from dataclasses import dataclass
from time import monotonic_ns

from mousechord.bindings import title
from mousechord.engine import WHEEL, extend_path, unpack


def clock():
    return monotonic_ns() // 1_000_000


def action_name(script):
    kind, speed, body = unpack(script)
    lines = body.splitlines()
    commands = [line.strip().partition(" ")[0] for line in lines if line.strip()]
    if "text" in commands or "open" in commands or ("focus" in commands and title(body).startswith("focus ")):
        # A single custom step can contain private text, paths, or window titles.
        name = " → ".join(commands[:6]) + (" …" if len(commands) > 6 else "")
    elif kind == "Recording" or (len(commands) > 1 and title(body).startswith("Macro")):
        name = f"{len(commands)} steps · " + " → ".join(commands[:6])
    else:
        name = title(body)
    return (f"{kind} · " if kind else "") + name + (f" · {speed}" if speed != "Recorded" else "")


@dataclass(frozen=True)
class Entry:
    ms: int
    stage: str
    subject: str
    detail: str


class TestSession:
    """A bounded stream from the Windows pump and playback worker to Tk."""
    def __init__(self, live=False, app="*", bounds=(0,0,0,0)):
        self.live = live
        self.app = app
        self.bounds = bounds
        self.start = clock()
        self.events = deque(maxlen=512)
        self.trail = deque(maxlen=360)
        self.down = {}
        self.raw_down = set()
        self.last_point = -100
        self.state = "Starting"
        self.device = "Waiting for a device report"
        self.labels = {}
        self.step = 48

    def emit(self, stage, subject, detail):
        self.events.append(Entry(clock()-self.start, stage, subject, detail))

    def inside(self, x, y):
        left, top, right, bottom = self.bounds
        return left <= x < right and top <= y < bottom

    def input(self, b, pressed, t, x, y, app, mods, delta=0):
        if pressed:
            key = mods+"+"+b if mods else b
            if b in WHEEL:
                self.emit("Wheel", key, f"Delta {delta:+d} · {app}")
            else:
                self.emit("Down", key, f"Pressed · {app}")
                if not self.down:
                    self.trail.clear()
                    self.trail.append((x,y))
                    self.last_point = t
                self.down[b] = (t, x, y, "")
        else:
            previous = self.down.pop(b, None)
            if previous is None:
                self.emit("Up", b, "No matching press in this session.")
            else:
                start, _, _, path = previous
                self.emit("Up", b, f"Held {max(0,t-start)} ms" +
                          (f" · pointer path {path}" if path else ""))
                self.trail.append((x,y))

    def motion(self, x, y, t):
        if not self.down:
            return
        if t-self.last_point >= 12:
            self.trail.append((x,y))
            self.last_point = t
        for b, (start, sx, sy, path) in self.down.items():
            new = extend_path(path, x-sx, y-sy, self.step)
            if new is not None:
                self.down[b] = (start, x, y, new)
                if new != path:
                    self.emit("Motion", b+" · "+new,
                              f"Pointer crossed {self.step} px. Only a configured gesture can run.")

    def hardware(self, mouse, b, pressed, custom):
        self.device = f"{mouse.name[:28]} · {mouse.key[:5]} · {'custom' if custom else 'shared'}"
        if pressed and b not in WHEEL:
            self.raw_down.add((mouse.handle, b))
        elif not pressed:
            self.raw_down.discard((mouse.handle, b))
        self.emit("Device", b + (" ↓" if pressed else " ↑"), self.device)

    def reset_state(self):
        self.down.clear()
        self.raw_down.clear()
        self.trail.clear()
        self.device = "Waiting for a device report"

    def bind(self, engine, profile):
        """Index the compiled objects themselves, including delayed taps and holds."""
        engine.trace = Decisions(self, engine, profile)


class Decisions:
    def __init__(self, session, engine, profile):
        self.session = session
        self.profile = profile
        self.config = engine.c
        self.lookup = {}
        for app, key, trigger, script in engine.c["rules"]:
            if key.startswith("Key "):
                continue
            rules = engine.profiles[app.lower()][key]
            self.lookup[id(rules)] = (app.lower(),key)
            session.labels[id(rules[trigger])] = action_name(script)

    def log(self, stage, subject, reason):
        self.session.emit(stage, subject, reason.rstrip(".")+" · "+self.profile)

    def choose(self, b, mods, app, rules):
        query = mods+"+"+b if mods else b
        if not rules:
            related = [(a,k) for a,k,_,_ in self.config["rules"]
                       if not k.startswith("Key ") and k.split("+")[-1] == b]
            if related:
                options = ", ".join(dict.fromkeys(f"{k} in {a}" for a,k in related))
                reason = f"No match in {app}. Check modifiers or app. Saved for {options[:175]}."
            else:
                leaders = [k for a,k,m,_ in self.config["rules"] if m == "Chord "+b]
                reason = ("Hold "+", ".join(dict.fromkeys(leaders))+" first." if leaders else
                          "No binding for this button. Select it on the map to assign one.")
            self.log("Unbound", query, reason)
            return
        scope, key = self.lookup[id(rules)]
        where = "All apps" if scope=="*" else f"{scope} overrides global rules"
        if query != key:
            where += f" · no {query} rule, using {key}"
        if "Hold" in rules or "Repeat" in rules:
            where += f" · hold {self.config['hold']} ms"
        if any(m.startswith("Gesture ") for m in rules):
            where += f" · step {self.config['step']}"
        self.log("Rules", key, where+" · "+", ".join(rules))

    def fired(self, rules, mode):
        scope, key = self.lookup[id(rules)]
        name = self.session.labels[id(rules[mode])]
        self.log("Matched" if self.session.live else "Would run", f"{key} · {mode}",
                 f"{name} · {'All apps' if scope=='*' else scope}")
