"""Commands such as /quit, and the list that helps to type them. The text in the box decides everything; the list only follows it."""
import os
import time

COMMANDS = {  # name: (what it does, what comes after it)
    "/new": ("Start a new chat. This one is saved.", None),
    "/resume": ("Go back to an earlier chat.", "chat"),
    "/model": ("Choose which model answers.", "model"),
    "/yes": ("Choose how long your yes counts when the agent asks.", "yes"),
    "/tools": ("Look at the agent's tools and every other part of Monolith.", "part"),
    "/undo": ("Restore the previous version of a tool or part.", "changed"),
    "/stop": ("End the programs that are still running.", None),
    "/copy": ("Copy the last answer.", None),
    "/expand": ("Open or close the details of every turn.", None),
    "/splash": ("Show only the name. Any key goes back.", None),
    "/help": ("Show the commands and keys.", None),
    "/quit": ("Close Monolith. The chat is saved.", None),
}
ALSO = {"/exit": "/quit", "/clear": "/new"}
NONE = {"chat": "There are no earlier chats yet.", "model": "There are no models in config.json yet.",
        "part": "There are no tools yet.", "changed": "Nothing has an earlier version yet."}
MISS = {"yes": "No choice matches", "chat": "No chat matches", "model": "No model matches", "part": "No tool or part matches", "changed": "Nothing changed matches"}
HELP = [
    ("Commands", ", ".join(COMMANDS)),
    ("<CR>", "Send the message. While the agent works, it reads it at its next step."),
    ("<S-CR>", "Start a new line. <M-CR> and <C-j> work too."),
    ("<Esc>", "Let go of what is chosen, stop the agent, or close this list."),
    ("<Up>", "Bring back earlier messages, or take back a waiting one."),
    ("@", "Add the name of a file."),
    ("<Tab>, <S-Tab>", "Choose something in the chat. Then <Up> and <Down> move and read on, <CR> opens and closes it, <C-c> copies it."),
    ("<C-o>", "Open or close everything, or all of the turn in which something is chosen."),
    ("<M-Up>, <M-Down>", "Go from message to message."),
    ("<S-Up>, <S-Down>", "Select rows of the chat. <C-c> copies them."),
    ("<PageUp>, <PageDown>", "Scroll. <Home> and <End> go to the first and the latest message."),
    ("<C-z>, <M-z>", "Undo and redo in the text box."),
    ("mouse", "Click to open and close, drag to copy."),
    ("<C-c> twice", "Quit. The chat and your unsent text are saved."),
]


def menu(do, *args):
    """menu("follow") after the text changed, "begin" (ctrl+k), "command" (text) -> is it one, "run", "key" (name) -> used or not,
    "click" (number), "wheel" (step), "back", "rows" (columns, most) -> (rows, note), "entries"."""
    return {"follow": follow, "begin": begin, "command": command, "run": run, "key": key, "click": click, "wheel": wheel,
            "back": back, "rows": rows, "entries": entries}[do](*args)


def state():
    return m.s["ui"], m.s["ui"]["edit"], m.s["ui"].get("list")


def say(text, seconds=6):
    m.s["ui"]["say"] = text[:1].upper() + text[1:], time.monotonic() + seconds


# ---- reading the text ----

def command(text):
    """(command, what follows it or None) as it is typed, or None for an ordinary message."""
    text = text.strip("\n").lstrip()
    if not text.startswith("/") or "\n" in text:
        return None
    if text.startswith("//") and command(text[1:]):
        return command(text[1:])
    first, space, rest = text.partition(" ")
    if ALSO.get(first, first) not in COMMANDS:
        return None if rest.strip() or "/" in first[1:] else (first, None)
    after = (rest.split() or [""])[0]
    if ALSO.get(after, after) in COMMANDS:  # /resume /quit: the one typed last counts
        return command(rest)
    if rest.strip() and not COMMANDS[ALSO.get(first, first)][1]:  # /new ideas for the parser: a message, not a command
        return None
    return first, rest if space else None


def wanted(text, pos):
    """Which list belongs to this text: (kind, what is searched, where it starts)."""
    typed = command(text)
    if typed:
        name = ALSO.get(typed[0], typed[0])
        kind = COMMANDS.get(name, ("", None))[1]
        return (kind, typed[1].strip(), 0) if kind and typed[1] is not None else ("command", name, 0)
    at = text.rfind("@", 0, pos)
    if at >= 0 and not any(c.isspace() for c in text[at:pos]) and (at == 0 or text[at - 1].isspace()):
        return "file", text[at + 1:pos], at
    return None


def follow():
    """The text changed: show the list that belongs to it, or none."""
    ui, e, now = state()
    if not e["text"] and ui.get("aside") is not None:
        restore(ui)
    if now and now["kind"] in ("help", "source") and not e["text"]:
        return
    if e["text"] != ui.get("closed"):
        ui["closed"] = None
    want = None if e["back"] is not None or e["text"] and e["text"] == ui["closed"] else wanted(e["text"], e["pos"])
    if want and now and (now["kind"], now["search"], now["from"]) == want:
        return
    ui["list"] = None
    if want:
        kept = now["all"] if now and now["kind"] == want[0] else None
        ui["list"] = {"kind": want[0], "search": want[1], "from": want[2], "on": 0, "top": 0, "chosen": False, "all": kept}
        if want[0] in ("command", "file") and not entries():
            ui["list"] = None


def begin():
    """ctrl+k: start a command. What was being written comes back afterwards."""
    ui, e, _ = state()
    if not command(e["text"]):
        ui["aside"] = e["text"]
        fill("/")


def restore(ui):
    text, ui["aside"] = ui["aside"], None
    m.composer("set", text)
    ui["closed"] = text or None


def fill(text):
    m.composer("set", text)
    m.s["ui"]["closed"] = None
    follow()


def done(ui):
    ui["list"] = None
    m.composer("clear")
    if ui.get("aside") is not None:
        restore(ui)


# ---- the entries ----

def ago(when):
    gone = max(0, time.time() - when)
    for seconds, unit in ((86400, "day"), (3600, "hour"), (60, "minute")):
        if gone >= seconds:
            count = int(gone // seconds)
            return "%d %s%s ago" % (count, unit, "" if count == 1 else "s")
    return "just now"


def load(kind):
    """(name, description, note, what to type for it, value) for everything of this kind."""
    agent = m.s["agent"]
    if kind == "command":
        return [(name, about, "", name + (" " if after else ""), name) for name, (about, after) in COMMANDS.items()]
    if kind == "help":
        return [(name, about, "", "", None) for name, about in HELP]
    if kind == "model":
        return [(name, "", "in use" if name == agent.get("model") else "", name, name) for name in m.config()["models"]]
    if kind == "yes":
        guard = m.piece("guard")
        return [(key, text, "in use" if key == guard.until() else "", key, key) for key, text in guard.UNTIL.items()]
    if kind == "chat":
        chats = [chat for chat in m.sessions() if chat["id"] != agent["id"]]
        return [("%d  %s" % (n, " ".join(str(chat["title"] or "Untitled").split())), "",
                 "%s · %s" % (os.path.basename(str(chat["cwd"])), ago(chat["when"])), str(n), chat["id"]) for n, chat in enumerate(chats, 1)]
    if kind == "file":
        return files(agent["cwd"])
    out = []
    for part in m.pieces():
        note = "made by the agent" if part.get("made_by_agent") else "changed" if part.get("changed") else ""
        if kind == "part" or note and (not part.get("made_by_agent") or part.get("version", 1) > 1):
            out.append((part.get("when", 0), (part["name"], part.get("doc") or "", note, part["name"], part["name"])))
    if kind == "changed":  # the newest first
        return [entry for _, entry in sorted(out, key=lambda x: -x[0])]
    return sorted((entry for _, entry in out), key=lambda x: ("made by the agent", "changed", "").index(x[2]))


def files(folder):
    out, stop = [], time.monotonic() + 0.15
    for base, folders, names in os.walk(folder):
        folders[:] = sorted(x for x in folders if x[0] != "." and x not in ("node_modules", "__pycache__", "venv"))
        out += [os.path.relpath(os.path.join(base, name), folder) for name in names if name[0] != "."]
        if len(out) > 5000 or time.monotonic() > stop:
            break
    return [(name, "", "", name, name) for name in sorted(out, key=lambda x: (x.count("/"), x))]


def entries(box=None):
    """What fits the search, best first. Commands fit only by how they begin."""
    box = box or m.s["ui"]["list"]
    if box["all"] is None:
        box["all"] = load(box["kind"])
    search = box["search"].lower()
    if box["kind"] == "command":
        return [x for x in box["all"] if x[0].startswith(search)]
    if not search:
        return box["all"]

    def rank(x):
        name = x[0].lower()
        begins = name.startswith(search) or os.path.basename(name).startswith(search)
        words = (name + " " + x[1].lower() + " " + x[2].lower()).split()
        return (0 if x[3].lower() == search else 1 if begins else 2 if search in name
                else 3 if all(any(w.startswith(s) for w in words) for s in search.split()) else 9)
    ranked = sorted((rank(x), i) for i, x in enumerate(box["all"]))
    best = [i for r, i in ranked if r < 3] or [i for r, i in ranked if r < 9]
    return [box["all"][i] for i in best]


# ---- doing it ----

def run():
    """Do what the text says. When that is not possible, say why and leave the text."""
    ui, _, box = state()
    typed, after = command(m.composer("get"))
    name = ALSO.get(typed, typed)
    if box and box["kind"] == "command" and (box["chosen"] or name not in COMMANDS):
        name, after = entries()[box["on"]][4], None
    if name not in COMMANDS:
        return say("There is no command %s. Type / to see them all." % typed)
    kind = COMMANDS[name][1]
    if not kind:
        waiting = halt() if name == "/new" else ""
        if waiting is None:
            return
        done(ui)
        simple(ui, name)
        return give_back(ui, waiting)
    if after is None:
        return fill(name + " ")
    if not box or box["kind"] != kind:
        box = {"kind": kind, "search": after.strip(), "on": 0, "all": None}
    found = entries(box)
    if not found:
        return say("%s “%s”." % (MISS[kind], box["search"]) if box["search"] else NONE[kind])
    value, waiting = found[box["on"]][4], ""
    try:
        if kind == "chat":
            waiting = halt()
            if waiting is None:
                return
            m.new_agent(value)
        elif kind == "model":
            m.set_model(value)
            say("The model is now %s." % value)
        elif kind == "yes":
            m.config({"yes": value})
            say("Your yes now counts %s." % m.piece("guard").UNTIL[value])
        elif kind == "changed":
            said = str(m.undo(value) or "")
            say("The previous version of %s is back." % value if "before" in said else said.split(";")[0] + ".")
    except Exception as error:
        return say(str(error).split("\n")[0])
    done(ui)
    give_back(ui, waiting)
    if kind == "part":
        ui["list"] = {"kind": "source", "search": "", "from": 0, "on": -1, "top": 0, "all": [], "name": value, "lines": None}


def halt():
    """Another chat is wanted while the agent works here: stop the work first, so that nothing goes on unseen.
    Returns the messages that were still waiting, or None when it does not stop."""
    agent = m.s["agent"]
    if not agent["busy"]:
        return ""
    with m.s["lock"]:
        waiting = list(agent["queue"])
        agent["queue"].clear()
    m.stop()
    until = time.monotonic() + 2
    while agent["busy"] and time.monotonic() < until:
        time.sleep(0.01)
    if agent["busy"]:
        agent["queue"][:0] = waiting
        say("The agent is still stopping. Please try again in a moment.")
        return None
    say("The work in the other chat was stopped. /resume goes back to it.")
    return "\n\n".join(waiting)


def give_back(ui, waiting):
    """Messages the model never read go back into the text box."""
    if waiting:
        text = m.composer("get")
        m.composer("set", waiting + ("\n\n" + text if text.strip() else ""))


def simple(ui, name):
    if name == "/help":
        ui["list"] = {"kind": "help", "search": "", "from": 0, "on": -1, "top": 0, "all": None}
    elif name == "/new":
        m.new_agent()
    elif name == "/splash":
        m.splash()
    elif name == "/stop":
        stop_programs()
    elif name == "/expand":
        m.frame("expand")
    elif name == "/quit":
        m.s["quit"] = True
    elif name == "/copy":
        answer = next((x["text"] for x in reversed(m.s["agent"]["items"]) if x["kind"] == "text"), None)
        m.copy(answer.strip()) if answer else say("There is no answer to copy yet.")


def stop_programs():
    said, m.s["ui"]["alive"] = m.stop_programs(), None
    if not m.programs():  # the chat must not go on saying that they run
        for item in m.s["agent"]["items"]:
            if item["kind"] == "done":
                item["running"] = []
        m.s["ui"]["dirty"] = True
    say(said if isinstance(said, str) and said else "The programs were ended." if said else "No programs are running.")


def finish(entry):
    """Complete the text with this entry."""
    ui, e, box = state()
    if box["kind"] == "file":
        e["mark"] = box["from"]
        m.composer("type", entry[3] + " ")
        ui["list"] = None
    else:
        fill(entry[3] if box["kind"] == "command" else command(e["text"])[0] + " " + entry[3])


def back():
    """Close what is open. The source of a part goes back to the list it came from."""
    ui, e, box = state()
    ui["list"] = None
    if box["kind"] == "source" and not e["text"]:
        fill("/tools ")
        names = [x[4] for x in entries()]
        if box["name"] in names:
            ui["list"].update(on=names.index(box["name"]), chosen=True)
    elif ALSO.get(*2 * ((command(e["text"]) or [""])[0],)) in COMMANDS:  # a closed command must not stand in front of the next message
        done(ui)
    elif box["kind"] != "help":
        ui["closed"] = e["text"]
        if ui.get("aside") is not None:
            restore(ui)


def key(name):
    """Only the keys that mean something for a list. False hands the key to the text box, so typing always works."""
    _, e, box = state()
    if name == "esc":
        back()
        return True
    if box["kind"] in ("help", "source"):
        step = {"up": -1, "down": 1, "pageup": -10, "pagedown": 10, "home": -99999, "end": 99999}.get(name)
        if step:
            box["top"] = max(0, box["top"] + step)
        return bool(step) or name in ("enter", "tab")
    found = entries()
    if name in ("up", "down"):
        if found:
            box.update(on=(box["on"] + (1 if name == "down" else -1)) % len(found), chosen=True)
    elif name in ("pageup", "pagedown"):
        wheel(8 if name == "pagedown" else -8)
    elif name == "tab" or name == "right" and e["pos"] == len(e["text"]) and e["mark"] in (None, e["pos"]):
        if found:
            finish(found[box["on"]])
    elif name == "enter":
        finish(found[box["on"]]) if box["kind"] == "file" else run()
    else:
        return False
    return True


def wheel(step):
    box = m.s["ui"]["list"]
    if box["kind"] in ("help", "source"):
        box["top"] = max(0, box["top"] + 3 * step)
    else:
        box.update(on=max(0, min(len(entries()) - 1, box["on"] + step)), chosen=True)


def click(number):
    box = m.s["ui"]["list"]
    box.update(on=number, chosen=True)
    finish(entries()[number]) if box["kind"] == "file" else run()


# ---- showing it ----

def fold(text, width):
    return [text[a:b] for a, b in m.wrap(text, max(4, width))] or [""]


def rows(w, most):
    """The rows above the text, each (spans, number to click or None), and a note for the upper edge."""
    box = m.s["ui"]["list"]
    if most < 1:
        return [], ""
    if box["kind"] == "source":
        return source(box, w, most)
    found, keys = entries(), box["kind"] == "help"
    if not found:
        said = "%s “%s”." % (MISS[box["kind"]], box["search"]) if box["search"] else NONE[box["kind"]]
        return [([["  " + line, "soft"]], None) for line in fold(said, w - 2)][:most], ""
    size, most = lambda text: m.draw("width", text), min(most, 22 if keys else 14)
    about = any(x[1] for x in found)
    side = max(size(x[2]) for x in found)
    if about and w - side < 46:  # narrow: the note goes in front of the description
        found, side = [x if not x[2] else (x[0], x[2][0].upper() + x[2][1:] + ". " + x[1], "", x[3], x[4]) for x in found], 0
    side += 2 if side else 0
    name_w = min(max(size(x[0]) for x in found), max(12, (w - side) * 2 // 5)) if about else w - 2 - side

    edge = min(w, side + max(name_w + 5 + size(x[1]) if about else 2 + size(x[0]) for x in found))  # the notes stand beside the names, not far away

    def entry(i):
        name, text, note = found[i][:3]
        on, out = i == box["on"], []
        number = name.index(" ") + 2 if box["kind"] == "chat" else 0
        names = [(" " * number if n else name[:number]) + part for n, part in enumerate(fold(name[number:], name_w - number))]
        texts = fold(text, w - name_w - 5 - (side if note else 0)) if about else []
        for n in range(max(len(names), len(texts))):
            a, b = names[n] if n < len(names) else "", texts[n] if n < len(texts) else ""
            spans = [["  ", "text"], [a, "chosen text bold" if on else "text" if keys else "soft"]]
            at = 2 + size(a)
            if b:
                spans += [[" " * (name_w + 5 - at), "text"], [b, "text" if on else "soft"]]
                at = name_w + 5 + size(b)
            if note and not n:
                spans += [[" " * max(1, edge - at - size(note)), "text"], [note, "text" if on else "soft"]]
            out.append((spans, None if keys else i))
        return out

    def page(top):
        out, i = [], top
        while i < len(found):
            new = entry(i)
            if out and len(out) + len(new) + (i + 1 < len(found)) > most:
                break
            out, i = out + new, i + 1
        return out, i

    if keys:
        while box["top"] and (box["top"] >= len(found) or page(box["top"] - 1)[1] == len(found)):
            box["top"] = min(box["top"], len(found)) - 1
    else:
        box["on"] = max(0, min(box["on"], len(found) - 1))
        box["top"] = min(box["top"], box["on"])
    out, end = page(box["top"])
    while not keys and end <= box["on"]:
        box["top"] += 1
        out, end = page(box["top"])
    if end < len(found) and most > 1:
        out = out[:most - 1] + [([["  %d more" % (len(found) - end), "soft"]], None)]
    return out[:most], ""


def source(box, w, most):
    """The code of a part, with long lines going on below."""
    if box["lines"] is None:
        try:
            code = str(m.show(box["name"])).expandtabs(4).rstrip()
        except Exception as error:
            code = str(error)
        plain = code.split("\n")
        try:
            box["lines"] = m.highlight(code, "python")
        except Exception:
            pass
        if not box["lines"] or ["".join(s[0] for s in line) for line in box["lines"]] != plain:
            box["lines"] = [[[line, "text"]] for line in plain]
    out, digits = [], len(str(len(box["lines"])))
    for n, line in enumerate(box["lines"], 1):
        row, used = [[str(n).rjust(digits) + "  ", "hint"]], 0
        for span in line:
            for c, size in m.draw("split", span[0]):
                if used + size > max(4, w - digits - 2):
                    out.append((row, None))
                    row, used = [[" " * (digits + 2), "hint"]], 0
                if len(row) > 1 and row[-1][1] == span[1]:
                    row[-1][0] += c
                else:
                    row.append([c, span[1]])
                used += size
        out.append((row, None))
    box["top"] = max(0, min(box["top"], len(out) - most))
    more = " · %d%%" % (100 * (box["top"] + most) // len(out)) if len(out) > most else ""
    return out[box["top"]:box["top"] + most], box["name"] + more + " · <Esc> to go back"
