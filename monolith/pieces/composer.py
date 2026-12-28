"""The text being written: editing, undo, history and drawing it. Everything is in m.s["ui"]["edit"]."""
import re
import time

FIRST = 0xF0000  # a long paste is one private character in the text; "pastes" says what it stands for
SAME = {"shift+enter": "ctrl+j", "alt+enter": "ctrl+j", "ctrl+enter": "ctrl+j", "ctrl+a": "home", "super+left": "home", "ctrl+e": "end",
        "super+right": "end", "ctrl+left": "alt+left", "ctrl+right": "alt+right", "super+z": "ctrl+z", "ctrl+_": "ctrl+z", "super+x": "ctrl+x",
        "ctrl+shift+z": "alt+z", "super+shift+z": "alt+z", "shift+super+z": "alt+z", "shift+backspace": "backspace", "ctrl+h": "backspace",
        "ctrl+d": "delete", "ctrl+w": "alt+backspace", "ctrl+backspace": "alt+backspace", "super+backspace": "ctrl+u"}


def composer(do, *args):
    """composer("type", text), "paste", "key" (name) -> used or not, "set", "get" (whole text), "unsent", "clear", "remember",
    "height" (columns, limit), "draw" (grid, x, y, w, h) -> caret, "click" (row, column, dragging), "picked" (selected text)."""
    e = m.s["ui"].setdefault("edit", dict(text="", pos=0, mark=None, top=0, width=60, undo=[], redo=[], cut="", pastes={},
                                          history=[], kept="", old=False, before="", back=None, goal=None, kind="", when=0.0, unsaved=0.0, follow=True))
    return {"type": write, "paste": paste, "key": key, "set": put, "get": get, "unsent": unsent, "clear": lambda e: put(e, ""), "remember": remember,
            "height": height, "draw": draw, "click": click, "picked": picked, "rows": rows}[do](e, *args)


# ---- the text as it is seen ----

def seen(e, start, end):
    """(from, to, shown, columns, is a paste) for every visible character of one line."""
    out, at, plain = [], start, ""

    def flush():
        nonlocal at, plain
        begin, i = at, 0
        for c, size in m.draw("split", plain):
            for one in c:  # split leaves out invisible characters: find each one, so that positions stay true
                i = plain.index(one, i) + 1
            out.append((at, begin + i, c, size, False))
            at = begin + i
        if i < len(plain):
            out.append((at, begin + len(plain), "", 0, False))
            at = begin + len(plain)
        plain = ""
    for c in e["text"][start:end]:
        if c in e["pastes"] or c == "\t":
            flush()
            if c == "\t":
                shown = "    "
            else:
                lines = len(e["pastes"][c].splitlines())
                shown = "[pasted %d lines]" % lines if lines > 1 else "[pasted %d characters]" % len(e["pastes"][c])
            out.append((at, at + 1, shown, len(shown), c != "\t"))
            at += 1
        else:
            plain += c
    flush()
    return out


def rows(e):
    """The text wrapped at words: [from, to, characters] for each row on the screen."""
    width, out, start = max(4, e["width"]), [], 0
    for line in e["text"].split("\n"):
        row, used = [], 0
        for c in seen(e, start, start + len(line)):
            hangs = c[2] == " " and used == width  # the space after a full row stays on it
            if row and used + c[3] > width and not hangs:
                cut = next((i + 1 for i in range(len(row) - 1, -1, -1) if row[i][2] == " "), len(row)) if c[2] != " " else len(row)
                out.append([row[0][0], row[cut - 1][1], row[:cut]])
                row = row[cut:]
                used = sum(x[3] for x in row)
            row.append(c)
            used += c[3]
        out.append([row[0][0] if row else start, start + len(line), row])
        start += len(line) + 1
    return out


def caret(e, lines):
    for y, (start, end, row) in enumerate(lines):
        wraps = y + 1 < len(lines) and lines[y + 1][0] == end
        if start <= e["pos"] < end or e["pos"] == end and not wraps:
            return y, sum(c[3] for c in row if c[1] <= e["pos"])
    return len(lines) - 1, 0


def place(lines, y, x):
    """The position in the text under row y, column x."""
    start, end, row = lines[max(0, min(y, len(lines) - 1))]
    left = 0
    for c in row:
        if x < left + max(1, c[3] - c[3] // 2):
            return c[0]
        left += c[3]
    wraps = row and any(other[0] == end and other[0] != start for other in lines)
    return row[-1][0] if wraps else end


# ---- changing it ----

def clean(text):
    return "".join(c for c in text if c in "\n\t" or ord(c) >= 32 and not 127 <= ord(c) < 160 and ord(c) < FIRST)


def picked(e):
    if e["mark"] in (None, e["pos"]):
        return ""
    return whole(e, *sorted((e["mark"], e["pos"])))


def whole(e, a=0, b=None):
    return "".join(e["pastes"].get(c, c) for c in e["text"][a:b])


def get(e):
    return whole(e)


def unsent(e):
    """What must not be lost: an earlier message that is only looked at does not replace what was being written."""
    now = "" if e["kept"] and e["back"] is not None else whole(e)
    return "\n\n".join(dict.fromkeys(filter(str.strip, (e["before"], e["kept"], now)))) or now


def change(e, a, b, new, kind=""):
    """Every change goes through here, so that every change can be undone. Quick typing is undone together. "old" is the
    unsent text of last time: the first change replaces it, as if it were selected. It is "before" then, for <Up> and the next time."""
    now, was = time.monotonic(), whole(e)
    if e["old"]:
        remember(e, was)
    e["before"] = was if e["old"] else "" if was == e["before"] else e["before"]
    if not (kind == "typing" == e["kind"] and now - e["when"] < 1.5 and e["undo"]):
        e["undo"] = e["undo"][-300:] + [(e["text"], e["pos"])]
    e.update(text=e["text"][:a] + new + e["text"][b:], pos=a + len(new), mark=None, goal=None, back=None, redo=[], old=False,
             kind=kind, when=now, unsaved=now, follow=True)
    return True


def span(e):
    return [0, len(e["text"])] if e["old"] else sorted((e["pos"] if e["mark"] is None else e["mark"], e["pos"]))


def write(e, text):
    text, (a, b) = clean(text), span(e)
    return change(e, a, b, text, "typing" if a == b and text.isalnum() else "")


def paste(e, text):
    text = clean(text)
    if (text.count("\n") >= 8 or len(text) > 1500) and (len(text) > 20000 or (e["text"] or text)[:1] != "/"):  # Python stays in sight
        c = chr(FIRST + len(e["pastes"]))
        e["pastes"][c] = text
        return change(e, *span(e), c)
    return bool(text) and write(e, text)


def put(e, text):
    e.update(top=0, old=False)
    return change(e, 0, len(e["text"]), text)


def remember(e, text):
    if text.strip() and e["history"][-1:] != [text]:
        e["history"].append(text)
    e["before"] = "" if text == e["before"] else e["before"]  # now it is sent


def word(text, at, way):
    """The next edge of a word."""
    inside = lambda i: text[i].isalnum() or text[i] == "_"
    step = at - 1 if way < 0 else at
    while 0 <= step < len(text) and not inside(step):
        if text[step] >= chr(FIRST):  # a folded paste is one word of its own
            return step if way < 0 else step + 1
        step += way
    while 0 <= step < len(text) and inside(step):
        step += way
    return max(0, step + 1) if way < 0 else min(len(text), step)


def beside(e, way):
    """The position one visible character away."""
    text, pos = e["text"], e["pos"]
    start = text.rfind("\n", 0, pos) + 1
    end = text.find("\n", pos)
    end = len(text) if end < 0 else end
    if way < 0:
        return max(0, pos - 1) if pos == start else [c[0] for c in seen(e, start, pos)][-1]
    return min(len(text), pos + 1) if pos == end else seen(e, pos, end)[0][1]


def go(e, pos, select, goal=None):
    if select and e["mark"] is None:
        e["mark"] = e["pos"]
    elif not select:
        e["mark"] = None
    e.update(pos=pos, goal=goal, kind="", follow=True, old=False)
    return True


def key(e, name):
    text, pos, (a, b) = e["text"], e["pos"], span(e)
    lines = rows(e)
    y, x = caret(e, lines)
    start, end, row = lines[y]
    if y + 1 < len(lines) and lines[y + 1][0] == end and row:
        end = row[-1][0]
    select = "shift+" in name
    name = SAME.get(name, name)
    bare = name.replace("shift+", "")
    bare = SAME.get(bare, bare)
    moves = {"left": lambda: a if a != b and not select else beside(e, -1), "right": lambda: b if a != b and not select else beside(e, 1),
             "home": lambda: start, "end": lambda: end, "alt+left": lambda: word(text, pos, -1), "alt+right": lambda: word(text, pos, 1),
             "super+up": lambda: 0, "super+down": lambda: len(text)}
    if name == "ctrl+j":
        return write(e, "\n")
    if bare in moves:
        return go(e, moves[bare](), select)
    if bare in ("up", "down"):
        to = y + (1 if bare == "down" else -1)
        if 0 <= to < len(lines):
            goal = x if e["goal"] is None else e["goal"]
            return go(e, place(lines, to, goal), select, goal)
        return go(e, 0 if bare == "up" else len(text), True) if select else older(e, 1 if bare == "down" else -1)
    if name == "ctrl+z":
        return again(e, "undo", "redo")
    if name == "alt+z":
        return again(e, "redo", "undo")
    if name == "ctrl+y":
        return write(e, e["cut"])
    if name == "ctrl+x":
        if a != b:
            m.copy(whole(e, a, b))
            change(e, a, b, "")
        return True
    if name == "super+a":
        e.update(mark=0, pos=len(text))
        return True
    if name == "ctrl+o":  # beside a long paste: open it into its text
        at = next((i for i in (pos - 1, pos) if text[i:i + 1] in e["pastes"] and i >= 0), None)
        return at is not None and change(e, at, at + 1, e["pastes"][text[at]])
    line = text.rfind("\n", 0, pos) + 1
    after = text.find("\n", pos)
    after = len(text) if after < 0 else after
    erase = {"backspace": lambda: (beside(e, -1), pos), "delete": lambda: (pos, beside(e, 1)),
             "alt+backspace": lambda: (word(text, pos, -1), pos), "alt+d": lambda: (pos, word(text, pos, 1)),
             "ctrl+u": lambda: (line, pos), "ctrl+k": lambda: (pos, max(after, min(len(text), pos + 1)))}
    if name not in erase:
        return False
    if a == b:
        a, b = erase[name]()
        if name == "backspace" and text[:1] == "/" and pos > line and not text[line:pos].strip(" "):
            a = line + (pos - line - 1) // 4 * 4  # a step of indentation
    if a != b:
        if name not in ("backspace", "delete"):
            e["cut"] = whole(e, a, b)
        change(e, a, b, "", "erasing")
    return True


def again(e, take, give):
    if e[take]:
        e[give].append((e["text"], e["pos"]))
        e["text"], e["pos"] = e[take].pop()
        if whole(e) == e["kept"]:
            e["kept"] = ""
        e.update(mark=None, kind="", unsaved=time.monotonic(), follow=True)
    return True


def older(e, way):
    """The messages sent before, and back to what was being written."""
    if e["back"] is None:
        if way > 0 or not e["history"]:
            return False
        e["back"], e["parked"] = len(e["history"]), e["text"]
        if e["text"]:  # undo brings it back, and so does sending the earlier message
            e.update(undo=e["undo"][-300:] + [(e["text"], e["pos"])], kind="", kept=whole(e) if e["text"].strip() else "")
    at = max(0, e["back"] + way)
    if at >= len(e["history"]):
        e["back"], e["text"], e["kept"] = None, e["parked"], ""
    else:
        e["back"], e["text"] = at, e["history"][at]
    e.update(pos=len(e["text"]), mark=None, goal=None, follow=True, old=False)
    return True


def click(e, y, x, dragging=False):
    lines = rows(e)
    y = max(0, min(len(lines) - 1, y + e["top"]))
    pos, now = place(lines, y, max(0, x)), time.monotonic()
    if dragging:
        return go(e, pos, True)
    left = 0
    for c in lines[y][2]:
        if c[4] and left <= x < left + c[3]:  # a paste opens into its text
            return change(e, c[0], c[1], e["pastes"][e["text"][c[0]]])
        left += c[3]
    if pos == e.get("clicked") and now - e.get("clicked_at", 0) < 0.35:  # twice: the word
        to = word(e["text"], pos, 1)
        e.update(mark=word(e["text"], to, -1), pos=to, clicked=None)
        return True
    e.update(clicked=pos, clicked_at=now)
    go(e, pos, False)
    e["mark"] = pos
    return True


# ---- drawing ----

def height(e, width, limit):
    e["width"] = width
    return max(1, min(limit, len(rows(e))))


def colors(e):
    """The color of every character of Python, and of a message with braces; None for any other."""
    text = e["text"]
    if not m.menu("code", text):
        inside = {i for start, end, *_ in m.piece("user")._braces(text) for i in range(start, end)} if "{" in text else ()
        return inside and ["tool" if i in inside else "text" for i in range(len(text))]
    if (e.get("colors") or [None])[0] != text:
        name = re.match(r"/\w*", text)[0]
        out = ["tool"] * len(name) if name == "/" or callable(m.piece("user")._look(name[1:])) else ["tool"]
        whole = [c for line in m.piece("highlight").lines(text[1:].split("\n")) for t, style in line + [["\n", "text"]] for c in [style] * len(t)]
        e["colors"] = text, out + whole[len(out) - 1:]
    return e["colors"][1]


def draw(e, g, x, y, w, h):
    lines, (a, b) = rows(e), span(e)
    at, column = caret(e, lines)
    if e["follow"]:
        e["top"], e["follow"] = min(max(e["top"], at - h + 1), at), False
    e["top"] = top = max(0, min(e["top"], len(lines) - h))
    if not e["text"] and not m.s["ui"].get("ask"):
        m.draw("put", g, x, y, "Ask anything" + ", or / for Python" * (w > 31), "hint", None, x + w)
    tones = colors(e)
    for i, (start, _, row) in enumerate(lines[top:top + h]):
        left = x
        for c in row:
            m.draw("put", g, left, y + i, c[2], "soft" if c[4] else tones[c[0]] if tones else "text", "band" if a <= c[0] < b else None, x + w)
            left += c[3]
        if not row and a <= start < b:
            m.draw("put", g, x, y + i, " ", "text", "band")
    return (x + min(column, w), y + at - top) if top <= at < top + h else None
