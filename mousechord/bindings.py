"""Binding comparisons shared by the editor, imports and search."""
import re
from mousechord.engine import shortcut, unpack, compile_rules
from mousechord.templates import ACTIONS


def title(script):
    kind, _, script = unpack(script)
    if kind == "Recording":
        return f"Recording · {len(script.splitlines())} steps"
    return next((k for k,v in ACTIONS.items() if v == script),
                script.split("\n")[0] if "\n" not in script else f"Macro · {len(script.splitlines())} steps")


def conflicts(rows, proposed, editing=None):
    app, source, trigger, _ = proposed
    found = []
    for i, (other, key, mode, _) in enumerate(rows):
        if i == editing:
            continue
        if source.startswith("Key "):
            if key.startswith("Key ") and shortcut(source[4:]) == shortcut(key[4:]):
                found.append(i)
        elif app.casefold() == other.casefold() and source == key and (
                mode == trigger or "Instant" in (mode,trigger) or {mode,trigger} == {"Hold","Repeat"}):
            found.append(i)
    # When converting an existing tap to Instant its own row must also go.
    # A copy to a different button leaves the source intact.
    if found and editing is not None and editing < len(rows) and conflicts([rows[editing]], proposed):
        found = sorted([*found, editing])
    return found


def merge(rows, proposed, editing, replace=False):
    """Resolve against the destination without deleting the binding being copied."""
    hits = conflicts(rows, proposed, editing)
    if hits and not replace:
        raise ValueError("This trigger is already assigned. Review the existing action before replacing it.")
    result = list(rows)
    if hits:
        index = hits[0]
        for i in reversed(hits[1:]):
            del result[i]
    else:
        index = editing if editing is not None else len(rows)
    result[index:index+1] = [proposed]
    return result, index


def matches(query, *fields):
    def words(value):
        return re.findall(r"\w+", value.casefold())
    text = " ".join(words(" ".join(fields).replace("*","All apps")))
    return all(word in text for word in words(query))


def keywords(script):
    from mousechord.templates import GROUPS
    action = unpack(script)[2]
    alias = {"confirm": "alt tab enter switch apps windows",
             "switch": "alt tab previous window multitask"}
    if action.startswith("light "):
        return "display brightness " + ("decrease lower down dim" if "-" in action else "increase raise up brighter")
    groups = " ".join(g for g, items in GROUPS.items() if action in items.values())
    return groups + " " + alias.get(action, "")

def combo_plan(config, leader, pairs, app="*"):
    """Plan both actions together. Leave other rows and timing intact."""
    if not pairs or len(set(b for b, _ in pairs)) != len(pairs):
        raise ValueError("Choose different buttons for the two actions.")
    if any(b == leader for b, _ in pairs):
        raise ValueError("The held button and the second button must be different.")
    rows = list(config["rules"])
    replaced, index = [], None
    for b, action in pairs:
        row = [app.lower() or "*", leader, "Chord "+b, action]
        hits = conflicts(rows, row)
        for i in hits:
            if rows[i] != row:
                replaced.append(rows[i])
        rows, index = merge(rows, row, None, replace=True)
    data = dict(config, rules=rows)
    compile_rules(data)
    return data, index, replaced


def preview(script):
    """Readable preset descriptions. The executable steps stay separate."""
    labels = {"switch": "Switch to the previous app and release Alt.",
              "confirm": "Switch apps with Alt + Tab. Press Enter only if the Windows switcher stays open.",
              "noop": "Block this input.",
              "keys volumeup": "Raise the system volume by one step.",
              "keys volumedown": "Lower the system volume by one step.",
              "keys mute": "Mute or unmute system audio.",
              "keys play": "Play or pause the current media."}
    lines = []
    for step in script.splitlines():
        cmd, _, arg = step.partition(" ")
        if step in labels:
            line = labels[step]
        elif cmd == "keys":
            line = "Press " + " + ".join(k.title() for k in arg.split("+"))
        elif cmd == "wait":
            line = "Wait " + arg + " ms"
        elif cmd == "light":
            line = f"Change display brightness by {int(arg):+d}% on supported screens."
        else:
            line = step.capitalize() if not arg else cmd.title()+" "+arg
        lines.append(line)
    return "\n".join(lines)
