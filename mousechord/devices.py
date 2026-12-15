"""Hardware descriptions and per-mouse routing independent of the Windows API."""
from collections import deque
from dataclasses import dataclass
from hashlib import sha256
import re

from mousechord.engine import WHEEL, Engine

# The HID Button usage page assigns ordinal numbers, not shell positions.
STANDARD = ("Left", "Right", "Middle", "Back", "Forward")


def control(number):
    return STANDARD[number-1] if 1 <= number <= len(STANDARD) else f"Button{number}"


def identity(path):
    return sha256(path.casefold().encode("utf-8")).hexdigest()[:24]


@dataclass(frozen=True)
class Mouse:
    handle: int
    key: str
    name: str
    buttons: tuple
    wheel: bool
    tilt: bool

    @property
    def controls(self):
        return self.buttons + (WHEEL[:2] if self.wheel else ()) + (WHEEL[2:] if self.tilt else ())

    @property
    def caption(self):
        return f"{self.name[:28]} · {self.key[:5]} · {len(self.buttons)} buttons"


def describe(handle, path, count, tilt, product="", usages=(), wheel=None):
    vid = re.search(r"VID_([0-9A-F]{4}).*?PID_([0-9A-F]{4})", path, re.I)
    name = product.strip() or ("USB/HID " + ":".join(vid.groups()) if vid else "Windows mouse")
    numbers = sorted(set(n for n in usages if 0 < n <= 65535))
    if not numbers:
        numbers = range(1, min(65535, max(0, count))+1)
    return Mouse(handle, identity(path), name, tuple(map(control, numbers)),
                 bool(wheel if wheel is not None else count >= 3), bool(tilt))


def mouse_only(config):
    return {**{k: config[k] for k in ("gap", "step", "hold", "rate")},
            "rules": [row[:] for row in config["rules"] if not row[1].startswith("Key ")]}


def shared_profile(config, mice):
    """A virtual pointer or touchpad should not force shared inputs through Raw Input."""
    profiles = config.get("devices", {})
    active = [profiles.get(m.key, config) for m in mice]
    first = active[0] if active else config
    if any(c is not first and mouse_only(c) != mouse_only(first) for c in active[1:]):
        return None
    return first


def raw_edges(flags, delta, bits, previous):
    for i, name in enumerate(STANDARD):
        if flags & (1 << (2*i)):
            yield name, True
        if flags & (2 << (2*i)):
            yield name, False
    if delta and flags & 0x400:
        yield ("WheelUp" if delta > 0 else "WheelDown"), True
    if delta and flags & 0x800:
        yield ("WheelRight" if delta > 0 else "WheelLeft"), True
    # Some drivers also expose a raw button bitmap. Never alias the standard flags.
    changed = (bits ^ previous) & 0xffffffe0
    while changed:
        bit = changed & -changed
        yield control(bit.bit_length()), bool(bits & bit)
        changed ^= bit


class Router:
    """Only suppress candidate inputs. Match source-tagged packets on the pump thread.

    Native edges of a mouse with no matching rule are forwarded immediately.
    Never infer identity from the last device that moved.
    """
    def __init__(self, config, devices, send, native, notice=None):
        self.native = native
        self.engines = {m.handle: Engine(config.get("devices", {}).get(m.key, config), send, notice)
                        for m in devices}
        self.intercept = {key.split("+")[-1] for e in self.engines.values()
                          for profile in e.profiles.values() for key in profile}
        self.transparent = {b for b in ("Left", "Right") if b in self.intercept and
                            all(b in e.transparent or not any(
                                k.split("+")[-1] == b for profile in e.profiles.values() for k in profile)
                                for e in self.engines.values())}
        self.chords = {mode[6:] for engine in self.engines.values()
                       for profile in engine.profiles.values() for rules in profile.values()
                       for mode in rules if mode.startswith("Chord ")}
        self.apps = any(e.profiles.keys() - {"*"} for e in self.engines.values())
        self.waiting = deque()
        self.early = deque()
        self.blocked = {}
        self.forwarded = {}
        self.position = {}
        self.missed = False

    def hook(self, button, pressed, t, x, y, app, mods, allow=True, delta=0):
        if pressed:
            chord = button in self.chords and (self.waiting or any(
                "Chord " + button in p.rules for e in self.engines.values()
                for p in e.down.values()))
            if not allow or (button not in self.intercept and not chord):
                return False
            if button not in WHEEL:
                self.blocked[button] = self.blocked.get(button, 0)+1
        elif self.blocked.get(button):
            self.blocked[button] -= 1
            if not self.blocked[button]:
                del self.blocked[button]
        else:
            return False
        self.waiting.append((button, pressed, t, x, y, app, mods, delta))
        self.match(t)
        return True

    def raw(self, handle, button, pressed, t):
        if handle not in self.engines:
            return
        self.early.append((button, pressed, t, handle))
        self.match(t)

    def match(self, t):
        while self.early and t-self.early[0][2] > 85:
            self.early.popleft()
        remaining = deque()
        blocked_buttons = set()
        while self.waiting:
            entry = self.waiting.popleft()
            b, down, when, x, y, app, mods, delta = entry
            pair = None
            if b not in blocked_buttons:
                pair = next((p for p in self.early if p[:2] == (b, down)
                             and -15 <= p[2]-when <= 75), None)
            if pair is None and t-when < 80:
                blocked_buttons.add(b)
                remaining.append(entry)
                continue
            if pair is not None:
                self.early.remove(pair)
                handle = pair[3]
                pos = self.position.get(handle, (0, 0))
                if self.engines[handle].event(b, down, when, *pos, app, mods):
                    continue
            else:
                self.missed = True
                if not down:
                    # A missing release must never leave Hold or Repeat running.
                    for engine in self.engines.values():
                        engine.down.pop(b, None)
                        engine.swallowed.discard(b)
                        engine.pending.pop(b, None)
            if b not in WHEEL:
                n = self.forwarded.get(b, 0)
                if not down and not n:
                    continue
                self.forwarded[b] = n + (1 if down else -1)
                if (down and n) or (not down and n > 1):
                    continue
            self.native(b, down, delta)
        self.waiting = remaining

    def motion(self, handle, dx, dy, absolute=False):
        engine = self.engines.get(handle)
        if not engine:
            return
        if absolute:
            first = handle not in self.position
            self.position[handle] = (dx, dy)
            if engine.down:
                if first:
                    for p in engine.down.values():
                        p.x, p.y = dx, dy
                else:
                    engine.move(dx, dy)
        elif engine.down:
            x, y = self.position.get(handle, (0, 0))
            pos = (x+dx, y+dy)
            self.position[handle] = pos
            engine.move(*pos)

    def tick(self, now):
        self.match(now)
        for engine in self.engines.values():
            engine.tick(now)

    def busy(self):
        return bool(self.waiting or any(e.down or e.pending for e in self.engines.values()))

    def cancel(self, stop=False):
        if not stop:
            for b, down, *_ in self.waiting:
                if not down and self.forwarded.get(b):
                    self.forwarded[b] -= 1
                    if not self.forwarded[b]:
                        self.native(b, False, 0)
        self.waiting.clear()
        self.early.clear()
        for e in self.engines.values():
            e.cancel(focus=not stop)
        if stop:
            for button, count in self.forwarded.items():
                if count:
                    self.native(button, False, 0)
            self.forwarded.clear()
            self.blocked.clear()
