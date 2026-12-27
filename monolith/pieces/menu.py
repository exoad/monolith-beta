"""The text box as a Python line, and the list that helps to type. The text decides everything: one that begins with "/" is
Python for the user's own REPL, any other is a message."""
import itertools
import os
import re
import time


def menu(do, *args):
    """menu("typed") after the text changed, "code" (text) -> is it Python, "run", "key" (name) -> used or not, "click" (number),
    "wheel" (step), "back", "rows" (columns, most) -> [(spans, number)], "entries", "hint" -> the parameters of the call that is typed."""
    return {"typed": typed, "code": code, "run": run, "key": key, "click": click, "wheel": wheel, "back": back, "rows": rows, "entries": entries, "hint": hint}[do](*args)


def say(text, seconds=6):
    m.s["ui"]["say"] = text, time.monotonic() + seconds


# ---- reading the text ----

def code(text):
    """True for Python: it begins with "/", and not with the path of something that is really there. The disk is asked
    only when the first word is another one."""
    if text[:1] != "/":
        return False
    ui, word = m.s["ui"], re.match(r"(?:\\.|\S)*", text)[0]
    if (ui.get("word") or [None])[0] != word:
        path = re.sub(r"\\(.)", r"\1", word)
        ui["word"] = word, bool(path.strip("/")) and (os.path.exists(path) or os.path.exists(path.rstrip(".,:;?!")))
    return not ui["word"][1] or m.piece("user")._look(word[1:]) is not None


def wanted(text, pos):
    """The list for this text: (what it is for, what is searched, where that starts). For / and { names, for @ files, for a name
    what that function can be given; of /resume /quit what was typed last counts."""
    if code(text):
        found = re.match(r"/(\w+) +(.*)$", text)
        if found and m.piece("user")._choices(found[1]):
            return wanted(found[2], 0) if found[2][:1] == "/" else (found[1], found[2].strip(), 0)
        return ("/", text[1:], 0) if re.fullmatch(r"/\w*", text) else None
    found = re.search(r"(?<!\S)(@)(\S*)$|(?<!\{)(\{)((?:[^\W\d]\w*)?)$", text[:pos])
    return found and (found[1] or found[3], found[2] or found[4] or "", found.start())


def typed():
    """The text changed: show the list that belongs to it, or none."""
    ui, e = m.s["ui"], m.s["ui"]["edit"]
    now, want = ui.get("list"), e["back"] is None and e["text"] != ui.get("closed") and wanted(e["text"], e["pos"]) or None
    if not want or not now or (now["for"], now["search"], now["from"]) != want:
        ui["list"] = want and {"for": want[0], "search": want[1], "from": want[2], "on": 0, "top": 0, "chosen": False}
        if want and want[0] in "/@{" and not entries():
            ui["list"] = None


def hint():
    """The parameters of the function whose bracket is open before the caret."""
    e = (m.s.get("ui") or {}).get("edit")
    found = e and code(e["text"]) and re.search(r"(?<![\w.])([^\W\d]\w*)\([^()]*$", e["text"][:e["pos"]])
    if not found:
        return ""
    return m.piece("user")._signature(found[1], fn) if (fn := m.piece("user")._look(found[1])) else ""


# ---- the entries: (name, description, what to type, value) ----

def names(search):
    """The functions there are: the agent's tools, those for every day, and once something is typed everything else."""
    user = m.piece("user")
    screen = [name for name, source in m.s["source"].items() if re.search(rf"^def {name}\(.*\) -> None:", source, re.M)]
    near = [*m.s["tools"], *user._own(), *screen, *sorted(m.s["bare"])]
    more = [*(name for name, value in user._me()["space"].items() if callable(value)), *sorted(m.s["source"])] if search else []
    out = []
    for name in dict.fromkeys(near + more):
        if name.lower().startswith(search.lower()):
            about = (getattr(user._look(name), "__doc__", "") or "").strip().split("\n")[0]
            out.append(("/" + name, "Made by the agent. " * (name in m.s["tools"]) + about, "/" + name + (" " if user._choices(name) else "(" if user._wants(name) else ""), name))
    return out


def mentions(search):
    """What {…} in a message can name: the user's variables and the agent's tools, and once something is typed all tools."""
    import reprlib
    user = m.piece("user")
    return [("{%s}" % name, user._signature(name, value) if callable(value) else f"{type(value).__name__}  {reprlib.repr(value)}", "{%s}" % name, name)
            for name in user._names() if name.startswith(search) and (search or name not in m.s["base"]) for value in [user._look(name)]]


def files(folder):
    out, stop = [], time.monotonic() + 0.15
    for base, folders, some in os.walk(folder):
        folders[:] = sorted(x for x in folders if x[0] != "." and x not in ("node_modules", "__pycache__", "venv"))
        out += [os.path.relpath(os.path.join(base, name), folder) for name in some if name[0] != "."]
        if len(out) > 5000 or time.monotonic() > stop:
            break
    return [(name, "", name, name) for name in sorted(out, key=lambda x: (x.count("/"), x))]


def entries():
    """What fits the search, best first. The whole list is read once."""
    ui, box = m.s["ui"], m.s["ui"]["list"]
    if box["for"] in "/{":
        return (names if box["for"] == "/" else mentions)(box["search"])
    if (ui.get("all") or [None])[0] != box["for"] or not box["search"]:
        ui["all"] = box["for"], files(m.s["agent"]["cwd"]) if box["for"] == "@" else m.piece("user")._choices(box["for"])()
    return match(ui["all"][1], box["search"])


def match(some, search):
    search = search.lower()

    def rank(x):
        name = x[0].lower()
        words = (name + " " + x[1].lower()).split()
        return (0 if search in (x[2].lower(), str(x[3]).lower()) else 1 if name.startswith(search) or os.path.basename(name).startswith(search)
                else 2 if search in name else 3 if all(any(w.startswith(s) for w in words) for s in search.split()) else 9)
    ranked = sorted(((rank(x), i) for i, x in enumerate(some)) if search else ())
    return [some[i] for r, i in ranked if r < 3] or [some[i] for r, i in ranked if r < 9] if search else some


# ---- doing it ----

def more(e):
    """The new line, with its indentation, when the Python in the box goes on; None when enter runs it. A block goes on
    until an empty line; one that was brought back unchanged does not."""
    row = e["text"].split("\n")[e["text"].count("\n", 0, e["pos"])]
    row = re.sub("^/ *", "", row)
    indent, begins = re.match(" *", row)[0], re.search(r":\s*(#.*)?$", row)
    import codeop
    try:
        goes_on = codeop.compile_command(m.composer("get")[1:], symbol="exec") is None
    except (SyntaxError, ValueError, OverflowError):
        goes_on = False
    if goes_on or e["back"] is None and row.strip() and (indent or begins):
        return "\n" + (indent + "    " if begins else indent[4:] if re.match(r" *(return|pass|break|continue|raise)\b", row) else indent)


def run():
    """Do what the text says. When that is not possible, say why and leave the text."""
    ui, e, user = m.s["ui"], m.s["ui"]["edit"], m.piece("user")
    text, box = m.composer("get"), ui.get("list")
    if not (box and box["chosen"]) and (line := more(e)):
        return m.composer("type", line)
    what, want = text[1:].strip(), wanted(text, 0)
    if want and not box:  # the list was closed
        ui["closed"] = None
        typed()
        box = ui["list"]
    if want and box:
        found, what = entries(), want[1]
        if want[0] != "/":
            if not found:
                return say(nothing(box))
            what = f"{want[0]}({found[box['on']][3]!r})"
        elif found and (box["chosen"] or user._look(what) is None):
            what = found[box["on"]][3]
            if not box["chosen"] and (not want[1] or found[0] not in names("")):
                return finish(found[0])
    if what.isidentifier() and user._calls(what):  # a name alone calls it
        if user._wants(what):
            return fill("/" + what + (" " if user._choices(what) else "("))
        what += "()"
    why = user._wrong(what)
    if not why:
        m.composer("remember", text if "\n" in text else "/" + what)
        fill("")
        if why := m.user(what):
            fill(text)
    if why:
        say(why)
    m.scroll("end")


def fill(text):
    m.composer("set", text)
    typed()


def give_back(waiting):
    """Messages the model never read go back into the text box."""
    if waiting:
        text = m.composer("get")
        m.composer("set", waiting + ("\n\n" + text if text.strip() else ""))


def finish(entry):
    """Complete the text with this entry."""
    box, e = m.s["ui"]["list"], m.s["ui"]["edit"]
    if box["for"] in "@{":
        e["mark"] = box["from"]
        m.composer("type", entry[2] + " " * (box["for"] == "@"))
        m.s["ui"]["list"] = None
    else:
        fill(entry[2] if box["for"] == "/" else f"/{box['for']} {entry[2]}")


def back():
    """Close the list. A call that is whole goes with it, so that it does not stand in front of the next message."""
    ui, text = m.s["ui"], m.s["ui"]["edit"]["text"]
    whole = ui["list"]["for"] not in "/@{" or text == "/" or text[:1] == "/" and m.piece("user")._look(text[1:])
    ui.update(list=None, closed=None if whole else text)
    if whole:
        m.composer("clear")


def key(name):
    """Only the keys that mean something for a list. False hands the key to the text box, so typing always works."""
    box, e, found = m.s["ui"]["list"], m.s["ui"]["edit"], entries()
    if name == "esc":
        back()
    elif name in ("up", "down"):
        box.update(on=(box["on"] + (1 if name == "down" else -1)) % max(1, len(found)), chosen=bool(found))
    elif name in ("pageup", "pagedown"):
        wheel(8 if name == "pagedown" else -8)
    elif name == "tab" or name == "enter" and (box["for"] == "@" or box["for"] == "{" and (box["search"] or box["chosen"])) or name == "right" and e["pos"] == len(e["text"]) and e["mark"] in (None, e["pos"]):
        if found:
            finish(found[box["on"]])
    elif name == "enter" and box["for"] != "{":
        run()
    else:
        return False
    return True


def wheel(step):
    box = m.s["ui"]["list"]
    box.update(on=max(0, min(len(entries()) - 1, box["on"] + step)), chosen=True)


def click(number):
    m.s["ui"]["list"].update(on=number, chosen=True)
    key("enter")


# ---- showing it ----

def nothing(box):
    return f"Nothing matches “{box['search']}”." if box["search"] else "There is nothing to choose yet."


def rows(w, most):
    """The rows above the text, each (spans, number to click or None)."""
    box, found, most = m.s["ui"]["list"], entries(), min(most, 16)
    fold = lambda text, width: [text[a:b] for a, b in m.wrap(text, max(4, width))]
    if not found:
        return [([["  " + line, "soft"]], None) for line in fold(nothing(box), w - 2)][:max(0, most)]
    size = lambda text: m.draw("width", text)
    left = min(max(size(x[0]) for x in found), max(12, w * 2 // 5) if any(x[1] for x in found) else w - 2)
    box["on"] = max(0, min(box["on"], len(found) - 1))

    def page(top):
        """The rows from this entry on, and the first entry that has no room."""
        out = []
        for i in range(top, len(found)):
            style = ("chosen text bold", "text") if i == box["on"] else ("soft", "soft")
            a, b = fold(found[i][0], left), fold(found[i][1], w - left - 5)
            new = [([["  ", "text"], [x, style[0]], [" " * (left + 3 - size(x)), "text"], [y, style[1]]], i) for x, y in itertools.zip_longest(a, b, fillvalue="")]
            if out and len(out) + len(new) + (i + 1 < len(found)) > most:
                return out[:most - 1] + [([[f"  {len(found) - i} more", "soft"]], None)], i
            out += new
        return out[:max(0, most)], len(found)

    box["top"] = min(box["top"], box["on"])
    while page(box["top"])[1] <= box["on"]:
        box["top"] += 1
    return page(box["top"])[0]
