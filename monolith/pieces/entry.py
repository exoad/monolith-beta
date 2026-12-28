"""One call as in a REPL. The result hangs on it with └, and the calls of an agent that it started stand between them."""
import ast
import builtins
import re
import time

# the look of a call, all in one place: the joint of the result, the line beside inner calls, the color of both for each
# state, and the room that is kept for the time behind the call
JOINT, SIDE, ROOM = "└ ", "│ ", 8
LINES = {"error": "error", "warn": "warn"}  # failed, running or waiting; everything else is "border"
KEEP, MANY = 3, 5  # an agent with more than MANY calls shows its last KEEP


PLAIN = {n for n in dir(builtins) if n.islower()} - {"open"}  # python's own functions only prepare or show something


def entries(it, path=()):
    """The one row of a run. Agents that a script started stand under it; when starting one is all it did, it is that call."""
    spawned = [(c, a) for c in ([it] if it.get("agents") else it.get("calls") or []) for a in c.get("agents") or []]
    kids = [{"id": (*path, it["n"], k), "text": f"spawn({quoted(a['task'])})", "of": child({"started": it.get("started"), "seconds": it.get("seconds"), **c}, a), "agent": a, "kids": []}
            for k, (c, a) in enumerate(spawned)]
    memo, what = m.s["ui"].setdefault("texts", {}), (*path, it["n"], len(it.get("code") or ""), len(it.get("note") or ""), len(it.get("call") or ""), len(it.get("calls") or ()), it.get("ok"), it.get("running"))
    text = memo[what] = memo.get(what) or written(it)  # reading code is slow, and this runs with every frame
    if len(kids) == 1 and text.startswith(("spawn(", "agent(")) and not it.get("own"):
        return kids
    return [{"id": (*path, it["n"], -1), "text": text, "of": it, "agent": None, "kids": kids}]


def child(call, agent):
    """What is known of an agent, in the form of a call: it may be over before the others that were started with it."""
    last = agent["items"][-1] if agent["items"] else {}
    if last.get("kind") != "done":
        return {**call, "calls": []}
    said = next((x["text"] for x in reversed(agent["items"]) if x["kind"] == "text"), "")
    wrong = next((x["text"] for x in agent["items"] if x["kind"] == "notice" and x.get("error")), "")
    return {**call, "calls": [], "running": False, "ok": not wrong and not last.get("stopped"), "seconds": last.get("seconds"),
            "result": "stopped" if last.get("stopped") else wrong, "output": wrong or said}


def quoted(text):
    return '"' + " ".join(str(text).split()).replace('"', '\\"') + '"'


def making(it):
    """True when a tool was made or improved, and nothing else was run."""
    return it.get("event") in ("made", "improved") and (str(it.get("call") or "").endswith("(…)") or bool(it.get("ok")) and re.fullmatch(r"version \d+|done", str(it.get("result") or "")) is not None)


def written(it):
    """The call as normal Python. A script is `python("...")` with the agent's own note, unless one call does all the work."""
    if making(it):
        return f"make({quoted(it['tool'])})" if it["tool"] else "make()"
    if it.get("writing") and it["event"] == "ran":
        return f"python({quoted(it['note'])})" if it["note"] else "python()"
    if it.get("event") == "used" or not str(it.get("code") or "").strip():
        return " ".join(str(it.get("call") or it.get("tool") or "").split())
    ran = [c for c in it.get("calls") or [] if c.get("name") not in ("run", "changed", "ask")]
    one = single(it["code"])
    if one and len(ran) == 1 and one[0] == ran[0].get("name"):  # as it ran, with the values in place of the names
        one = one[0], " ".join(str(ran[0]["call"]).split())
    own = not it.get("ok") and not it.get("running") and any(c.get("ok") for c in ran)  # the call was fine: the script failed
    if one and len(ran) < 2 and not own:
        return one[1]
    made = [c for c in ran if c.get("name") in (m.s.get("tools") or ())]
    if len(made) == 1 and len(ran) == 1 and not own:  # its own tool did the work: that says more than a note such as "run"
        return " ".join(str(made[0]["call"]).split())
    note = " ".join(str(it.get("note") or "").split())
    return f"python({quoted(note)})" if note else "python()"


def single(code):
    """(name, text) of the call when a piece of code does nothing else worth telling."""
    try:
        body = ast.parse(code).body
    except (SyntaxError, ValueError):
        return None
    found = []
    for node in body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            continue
        if not isinstance(node, (ast.Expr, ast.Assign, ast.AnnAssign)):
            return None
        todo = [node.value] if node.value else []
        while todo:
            x = todo.pop()
            if isinstance(x, ast.Call) and not (isinstance(x.func, ast.Name) and x.func.id in PLAIN):
                found.append(x)
            elif isinstance(x, ast.Call) and x.func.id not in ("print", "str", "repr", "len") or isinstance(x, (ast.comprehension, ast.Lambda, ast.BinOp)):
                if any(isinstance(y, ast.Call) for y in ast.walk(x) if y is not x):
                    return None  # the call is only a part of what is worked out here
            else:
                todo += ast.iter_child_nodes(x)
    if len(found) != 1:
        return None
    name = ast.unparse(found[0].func)
    return (name, " ".join((ast.get_source_segment(code, found[0]) or "").split())) if re.fullmatch(r"\w+(\.\w+)*", name) else None


def middle(text, room):
    """A long text without its middle."""
    if m.cells(text) <= room:
        return text
    head = m.cells(text, max(1, room * 3 // 5)).rstrip("…")
    tail, left = "", room - m.cells(head) - 1
    for c in reversed(text):
        if m.cells(c + tail) > left:
            break
        tail = c + tail
    return head + "…" + tail


def spans(text, room):
    """A call in its colors, on one row."""
    text = m.short(text)
    found = re.match(r"([A-Za-z_][\w.]*)\((.*)\)$", text, re.S)
    if not found:
        return m.highlight(middle(text, max(1, room)))
    name = m.cells(found[1], max(4, room - 5))
    inside, light = middle(found[2], max(1, room - m.cells(name) - 2)), m.piece("highlight")
    command = re.fullmatch(r"([rf]?([\"\']))(.*?)(\2)?", inside, re.S) if name == "sh" else None
    if command:
        args = [[command[1], "string"], *light.shell(command[3]), [command[4] or "", "string"]]
    else:  # the bracket makes `name=` a parameter
        args = light.highlight("(" + inside)
        args[0][0] = args[0][0][1:]
    return [[name, "tool"], ["(", "soft"], *[a for a in args if a[0]], [")", "soft"]]


def span(seconds):
    if seconds < 0.05:
        return f"{max(0.01, seconds):.2f}s"
    return f"{seconds:.1f}s" if seconds < 60 else f"{int(seconds // 60)}m {int(seconds % 60):02}s"


def cost(it):
    """The time it took, as spans."""
    seconds = it.get("seconds")
    if it.get("running"):
        seconds = max(0.1, time.monotonic() - it["started"]) if it.get("started") else None
    return [[span(seconds), "side"]] if seconds and seconds >= 1 else []  # less says nothing


def line(before, what, act=None, bg=None):
    return {"spans": [s for s in [*before, *what] if s[0]], "bg": bg, "act": act}


def number(count, words):
    return [[str(count), "number"], [" " + words, "side"]]


def block(parts, key, pad):
    """What was opened: the code, an empty row, the output. Every row closes it again."""
    out = []
    for part in filter(None, parts):
        out += [line(pad, [], ("open", key))] if out else []
        out += [line(pad, r["spans"] if isinstance(r, dict) else r, ("open", key), isinstance(r, dict) and r["bg"] or "opened") for r in part]
    return out


def plain(one):
    """True when the row already shows all the code that ran."""
    return " ".join(str(one["of"].get("code") or "").split()) in (one["text"], f"print({one['text']})")


def source(one, shown, width):
    """The code that ran, or all of a call of which only `shown` cells had room. The code of a tool stands where it was made."""
    it, d = one["of"], m.piece("detail")
    if making(it) and it.get("ok") or it.get("own"):  # the user's own stands there whole
        return []
    if one.get("same"):  # each with its own note
        return [r for x in one["same"] for r in [*d.code("# " + " ".join(str(x["of"].get("note") or "again").split()), width), *source(x, shown, width)]]
    code = it.get("code") if it.get("event") != "used" else ""
    code = code or it.get("tool") == "python" and it.get("source")  # it was sent broken and did not run
    if code and not plain(one):
        return d.code(code, width)
    return d.code(one["text"], width) if m.cells(m.short(one["text"])) > shown else []


def result(one, width):
    """All that came out."""
    it, d, rows = one["of"], m.piece("detail"), []
    if making(it) and it.get("ok"):
        return d.diff(it["change"], width) if it.get("change") else d.code(it.get("code"), width)
    changed = [c["diff"] for c in [it, *(it.get("calls") or [])] if c.get("diff")]
    for change in changed:
        rows += [[[m.piece("short").fitted(m.short(change["path"]), width), "input"]]] if len(changed) > 1 and change.get("path") else []
        rows += d.diff(change, width)
    text = m.piece("mention").output(it)
    if not text.strip() and not rows and not it.get("ok"):
        text = it.get("result")
    return rows + d.output(text, width)


def inner(one, width, before):
    """The calls of an agent, one beside its line, without empty rows."""
    calls = one["kids"] or [e for x in one["agent"]["items"] if x["kind"] == "try" and not m.piece("mention").held(x) for e in entries(x, one["id"])]
    rows, key, shown = [], ("calls", one["id"]), calls
    if len(calls) > MANY:
        rows.append(line(before, m.piece("window").cut(m.piece("group").inside(calls[:-KEEP]), width - 8), ("open", key)))
        shown = calls if key in m.s["ui"]["open"] else calls[-KEEP:]
    for e in shown:
        e["live"] = one.get("live") and (e is calls[-1] or bool(one["kids"]))
    for kind, e, _, place, _ in m.group([("call", e, None) for e in shown]):
        rows += [line(before, [[e, "tool"]])] if kind == "name" else m.entry(e, width, before, place)
    if one.get("live"):  # while it works its height never shrinks, so what stands below stays where it is
        high, what = m.s["ui"].setdefault("high", {}), (one["id"], width, frozenset(m.s["ui"]["open"]))  # opened or closed by hand: measured anew
        high[what] = max(len(rows), high.get(what, 0))
        rows += [line(before, [])] * (high[what] - len(rows))
    return rows


def typed(it, spent, width):
    """What the user typed after the "/", on the ground of the user's messages."""
    rows = [s for n, spans in enumerate(m.piece("highlight").lines(it["code"].expandtabs(4).split("\n")))
            for s in m.piece("wrap").spans([["" if n else "/", "tool"], *spans], width - 4 - ROOM * bool(spent))]
    return [line([["  ", "soft"]], [*s, *([["  ", "side"], *spent] if spent and not n else [])], None, "band") for n, s in enumerate(rows)]


def ease(rows, one, tone):
    """The word running goes softly over into the result: its row takes a third of a second to its colors."""
    w = m.s["ui"].setdefault("windows", {}).get(one["id"]) or {}
    if tone == "warn":
        w["ended"] = None
        return rows
    if w.get("ended", 0) is None:
        w["ended"] = time.monotonic()
    n = int((time.monotonic() - w["ended"]) / 0.35 * 32) if w.get("ended") else 32
    if n < 32:
        m.s["ui"]["easing"] = True
        for r in rows:
            r["spans"] = [[s[0], f"mix:warn:{s[1].split()[0]}:{n} " + " ".join(s[1].split()[1:])] if s[0].strip() and s[1].split()[0] != "warn" else s for s in r["spans"]]
    return rows


def waits(one):
    """True while the user is asked something and this run is the one that asks."""
    asked = m.s["agent"].get("question")
    if not asked or asked.get("answer") is not None or one["agent"] and any(x["kind"] == "try" and x.get("running") for x in one["agent"]["items"]):
        return False
    return asked.get("by") in (None, one["of"].get("n"))


def task(one, room):
    """What a run in a group was for: the note of a script, the command of sh, else what stands in the brackets."""
    it, light = one["of"], m.piece("highlight")
    name, _, args = m.short(one["text"]).partition("(")
    if name == "python":
        note = " ".join(str(it.get("note") or "").split())
        return [[middle(note, room), "string"]] if note else light.highlight(middle((str(it.get("code") or "").strip() or "…").split("\n")[0], room))
    command = re.match(r'"((?:[^"\\]|\\.)*)"', args) if name == "sh" else None
    if command:
        return light.shell(middle(command[1].replace('\\"', '"'), room), "text")
    return light.highlight(middle(args[:-1], room))


def entry(one, width, before=(), place=None):
    """The rows of one call. width: what is left for it beside `before`, the lines of the calls around it. With a place it is
    one of a group, whose name stands above: then what it was for and what came back share a row."""
    before, is_open, it = list(before) or [["  ", "soft"]], m.s["ui"]["open"], one["of"]
    room = width - sum(m.cells(s[0]) for s in before) - 2
    words, tone, spent = *m.mention(it), cost(it)
    if it.get("running") and not one["kids"] and waits(one):
        words, spent = "waiting for you", []
    if making(it) and it.get("ok"):
        words = "unchanged" if it.get("same") else f"+{sum(r[1] == '+' for r in it['change'])} -{sum(r[1] == '-' for r in it['change'])}" if it.get("change") else m.piece("mention").many(len(str(it.get("code") or "").strip().splitlines()), "line")
    if one.get("same"):
        words = words.replace("failed", f"failed {len(one['same'])} times", 1)
    state = LINES.get(tone.split()[0], "border")
    out, shut = ("out", one["id"]), ("shut", one["id"])

    # what comes out while it runs; it stays until the next call or words begin
    window = []
    if one.get("live") and not one["agent"] and not one["kids"] and not {out, shut} & is_open:
        shown = m.window(one, room - 2 if place else room)
        window = [line([*before, *([["  ", "soft"]] if place else []), [SIDE, state]], s, ("open", shut)) for s in shown]
        part = re.findall(r"\d+(?:\.\d+)?%", "".join(s[0] for s in shown[-1])) if shown else []
        if part and words.startswith("running"):
            words = "running " + part[-1]  # the same number as in the line above it
    elif it.get("ok") and not it.get("running") and not it.get("own") and not {out, shut} & is_open and (
            it.get("event") == "used" or single(it.get("code") or "") and one["text"].partition("(")[0] in (m.s.get("tools") or ())):  # a tool that the agent made
        window = [line([*before, [SIDE, state]], s, ("open", out)) for s in m.piece("window").kept(it, room) if "".join(x[0] for x in s) != words]

    # the call, with its time behind it; a long argument makes room for them, and for more digits while they count
    size = sum(m.cells(s[0]) for s in spent)
    left = max(8, room - 2 - max(size, ROOM if room > 40 else 0))
    code = source(one, room // 2 if place else left, room - 2)
    whole = result(one, room - 2) if out in is_open or not code and not it.get("running") else []
    if len(whole) == 1 and "".join(s[0] for s in (whole[0] if isinstance(whole[0], list) else whole[0]["spans"])).strip() == m.short(words):
        whole = []  # nothing more to see
    act = ("open", out) if code or whole or it.get("running") else None
    pad = [*before, ["  ", "soft"]]
    if place:
        words, aim = m.short(words), room - size - 2 * bool(size) - 2
        what = task(one, max(8, aim * 11 // 20, aim - m.cells(words) - 2))
        words = middle(words, max(4, aim - sum(m.cells(s[0]) for s in what) - 2))
        said = ease([line([], m.piece("mention").tint(words, tone))], one, tone)[0]["spans"] if one.get("live") else m.piece("mention").tint(words, tone)
        rows = [line([*before, [SIDE if place == "mid" else JOINT, state]], [*what, *([["  ", "soft"], *said] if words else []), ["  " if spent else "", "side"], *spent], act)]
        pad = [*before, [SIDE if place == "mid" else "  ", "border"]]
        return rows + window + (block([code, whole], out, pad) if out in is_open else [])
    rows = typed(it, spent, width) if it.get("own") else [line(before, [*spans(one["text"], left), ["  " if spent else "", "side"], *spent], ("enter", one["id"]) if one["agent"] else act)]
    if one["agent"] or one["kids"]:  # its calls stand between the code and what came back
        rows += block([code], out, pad) if out in is_open and not one["agent"] else []
        rows += inner(one, width, [*before, [SIDE, state]])
        code = []
    if it.get("own") and not window and (it.get("ok") or it.get("running")):
        below = it.get("below", m.s["agent"]["items"][-1] is not it)
        if below and it.get("running") or not (it.get("output") or any(c.get("diff") for c in it["calls"]) or it.get("running") and time.monotonic() - it["started"] > 0.3):
            return rows  # what gives nothing shows nothing; and no row comes and goes above other rows
        whole = [w if isinstance(w, list) else w["spans"] for w in result(one, room - 2)]
        if it.get("ok") and not it.get("running") and not below:  # as in a REPL: all that came out, up to about a screen
            most = max(12, m.s["ui"].get("size", (80, 24))[1] - 6)
            act = ("open", out) if len(whole) > most else None
            if act and out not in is_open:
                whole = [*whole[:most - 1], [[f"{len(whole) - most + 1} more", "side"]]]
            return rows + [line([*before, [JOINT if w is whole[-1] else SIDE, state]], w, act) for w in whole]
    words = middle(m.short(words), max(4, room - 2))
    end = [line([*before, [JOINT, state]], m.piece("mention").tint(words, tone), act)] * bool(words)  # what gives nothing shows nothing
    rows += window + (ease(end, one, tone) if one.get("live") else end)
    return rows + (block([code, whole], out, pad) if out in is_open else [])
