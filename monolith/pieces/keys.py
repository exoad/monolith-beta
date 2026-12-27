"""What the terminal sends, as events: ("key", name), ("text", str), ("paste", str), ("focus", bool) and the mouse."""
import re

CSI = re.compile(rb"\x1b\[([<>=?]?)([0-9:;]*)([@-~])")
DEEP = re.compile(rb"\x1bP[01]\$r")
ARROWS = dict(zip("ABCDHF", ("up", "down", "right", "left", "home", "end")))
NUMBERED = {1: "home", 3: "delete", 4: "end", 5: "pageup", 6: "pagedown", 7: "home", 8: "end"}
CODES = {8: "backspace", 9: "tab", 13: "enter", 27: "esc", 127: "backspace", 57414: "enter", 57417: "left", 57418: "right",
         57419: "up", 57420: "down", 57421: "pageup", 57422: "pagedown", 57423: "home", 57424: "end", 57426: "delete"}
BYTES = {0: "ctrl+space", 8: "ctrl+backspace", 9: "tab", 13: "enter", 27: "esc", 31: "ctrl+_", 127: "backspace"}


def keys(data, over=False):
    """keys(bytes, over) -> (events, bytes to keep for next time). over: nothing more is coming, so a lone esc is esc."""
    events, at = [], 0
    while at < len(data):
        found = one(data, at, over)
        if found is None:
            break
        event, at = found
        if event and event[0] == "text" and events and events[-1][0] == "text":
            events[-1] = ("text", events[-1][1] + event[1])
        elif event:
            events.append(event)
    return events, data[at:]


def one(data, at, over):
    """The event that starts here and where the next one starts; None when it is not complete."""
    first = data[at]
    if first != 27:
        if first < 32 or first == 127:
            return ("key", BYTES.get(first) or "ctrl+" + chr(first + 96)), at + 1
        end = at + (1 if first < 0xC0 else 2 if first < 0xE0 else 3 if first < 0xF0 else 4)
        if end > len(data) and not over:
            return None
        return ("text", data[at:end].decode("utf-8", "replace")), end
    if data.startswith(b"\x1b[200~", at):
        end = data.find(b"\x1b[201~", at)
        if end < 0:
            return None
        return ("paste", data[at + 6:end].decode("utf-8", "replace").replace("\r\n", "\n").replace("\r", "\n")), end + 6
    if data.startswith((b"\x1b\x1b[", b"\x1b\x1bO"), at):  # alt sent as one more esc, or esc and then the mouse
        found = one(data, at + 1, over)
        if found is None or found[0] and found[0][0] == "key":
            return found and (("key", "alt+" + found[0][1]), found[1])
    found = CSI.match(data, at)
    if found:
        return sequence(*found.groups()), found.end()
    if DEEP.match(data, at):
        return answer(data, at)  # also when the rest of it comes late
    after = data[at + 1:at + 2]
    if after in (b"", b"[", b"O", b"]", b"P", b"_") and not over:
        if after == b"O" and len(data) > at + 2:
            name = ARROWS.get(chr(data[at + 2]), "enter" if data[at + 2] == 77 else "")
            return name and ("key", name), at + 3
        if after in (b"]", b"P", b"_"):
            return answer(data, at)
        return None
    if after == b"O" and len(data) > at + 2:
        return one(data, at, False)
    if after in (b"", b"\x1b"):
        return ("key", "esc"), at + 1
    kind, name = one(data, at + 1, True)[0]
    end = one(data, at + 1, True)[1]
    if name.isupper():
        name = "shift+" + name.lower()
    return ("key", {"b": "alt+left", "f": "alt+right"}.get(name, "alt+" + name)), end


def answer(data, at):
    """What the terminal says about itself. Only one thing matters: whether it kept a 24 bit color."""
    end = re.compile(rb"\x07|\x1b\\").search(data, at + 2)
    if not end:
        return None
    return ("deep", True) if DEEP.match(data, at) and re.search(rb"48[:;]2[:;]", data[at:end.start()]) else None, end.end()


def sequence(private, body, last):
    last = last.decode()
    parts = [[int(n or 0) for n in part.split(b":")] for part in body.split(b";")] if body else []
    first = [part[0] for part in parts]
    if private == b"<" and len(first) == 3:
        return pointer(first[0], first[1] - 1, first[2] - 1, last == "M")
    if private:
        return None
    if last in "IO" and not first:
        return "focus", last == "I"
    if len(parts) > 1 and parts[1][1:2] == [3]:
        return None  # a key let go
    held = max(0, first[1] - 1) if len(first) > 1 else 0
    mods = "".join(name for bit, name in ((4, "ctrl+"), (2, "alt+"), (1, "shift+"), (8, "super+")) if held & bit)
    if last == "~" and first and first[0] == 27 and len(first) > 2:
        return coded(first[2], mods)
    if last == "~" and first and first[0] in NUMBERED:
        return "key", mods + NUMBERED[first[0]]
    if last == "u" and first:
        return coded(first[0], mods)
    if last == "Z":
        return "key", "shift+tab"
    return ("key", mods + ARROWS[last]) if last in ARROWS else None


def coded(code, mods):
    if code in CODES:
        return "key", mods + CODES[code]
    if 57399 <= code <= 57408:
        return "text", str(code - 57399)
    if code < 32 or code > 57343:
        return None
    letter = chr(code)
    if mods in ("", "shift+"):
        return "text", letter.upper() if mods else letter
    if letter == " ":
        return "key", mods + "space"
    if letter.isupper() and "shift+" not in mods:
        mods += "shift+"
    return "key", mods + letter.lower()


def pointer(code, x, y, down):
    if code & 64:
        return ("wheel", x, y, -1 if not code & 3 else 1) if code & 3 < 2 else None
    if code & 32:
        return "move" if code & 3 == 3 else "drag", x, y
    return "down" if down else "up", x, y, code & 3
