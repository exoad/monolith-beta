"""The conversation as rows, as in a REPL: a call and what came out, the runs of one function together."""
import os
import re

KEEP, MANY = 5, 9  # a finished turn with more than MANY calls shows the last KEEP


def row(spans=(), bg=None, act=None):
    return {"spans": list(spans), "bg": bg, "act": ("open", act) if act else None}


def place():
    """The items on the screen, whether work goes on there, and the calls that led there."""
    items, busy, way = m.s["agent"]["items"], bool(m.s["agent"].get("busy") or (m.s.get("user") or {}).get("busy")), []
    for step in m.s["ui"].get("path") or []:
        found, busy_now, at = None, busy, way[-1]["id"] if way else ()
        while len(at) < len(step["id"]):  # one step may go through several agents
            it = next((x for x in (found["agent"]["items"] if found else items) if x.get("n") == step["id"][len(at)] and x["kind"] == "try"), None)
            found = next((e for x in m.piece("entry").entries(it, at) for e in [x, *x["kids"]] if e["id"] == step["id"][:len(at) + 2]), None) if it else None
            if not found or not found["agent"]:
                return items, busy, way
            busy_now, at = busy_now and bool(found["of"].get("running")), found["id"]
        if found:
            items, busy = found["agent"]["items"], busy_now
            way.append(found)
    return items, busy, way


def own(path):
    """True for a file that is not the user's work: in the program's own store, or left by Python beside a script."""
    home = m.s.get("home")
    path = os.path.realpath(os.path.expanduser(str(path)))
    return "__pycache__" in path.split(os.sep) or bool(home) and any(path.startswith(os.path.realpath(os.path.join(home, part)) + os.sep) for part in ("history", "pieces"))


def remark(it):
    """True for a few words between two calls; a long text or a table is never folded away."""
    text = str(it.get("text") or "")
    return len(text) < 420 and not re.search(r"^(\s*\||```|#)", text, re.M)


def turns(items, busy):
    """Lists of items, each from one message of the user to the next, and whether the turn is over."""
    out = []
    for it in items:
        if it["kind"] == "user" or not out or out[-1][-1]["kind"] == "done":
            out.append([])
        out[-1].append(it)
    return [(t, i < len(out) - 1 or not busy or t[-1]["kind"] == "done") for i, t in enumerate(out)]


def parts(turn, over, path):
    """[(kind, item or call or number, key)]: the turn in order; the earlier calls of a finished long one are one row."""
    held, every = m.piece("mention").held, []
    for it in turn:
        if it["kind"] == "thought" and it.get("done") and (it.get("seconds") or 0) < 1:
            continue  # too short to be shown
        if it["kind"] == "try":
            every += [] if held(it) else [("call", one, ("call", one["id"])) for one in m.piece("entry").entries(it, path)]
        else:
            every.append((it["kind"], it, (it["kind"], (*path, it["n"]))))
    mine = lambda p: p[0] == "call" and not p[1]["of"].get("own")  # what the user has typed is never folded
    calls = [i for i, p in enumerate(every) if mine(p)]
    if calls and turn[-1].get("stopped") and not every[calls[-1]][1]["of"].get("ok"):  # it did not fail, the user ended it
        one = every[calls[-1]][1]
        every[calls[-1]] = ("call", {**one, "of": {**one["of"], "result": "stopped"}}, ("call", one["id"]))
    if not over or len(calls) <= MANY:
        return every
    out, fold = [], None
    for i, p in enumerate(every):
        if i < calls[-KEEP] and (mine(p) or p[0] == "thought" or p[0] == "text" and remark(p[1]) or p[0] == "notice" and not p[1].get("error")):
            if fold is None:
                fold = ("calls", [], ("calls", p[2][1]))
                out.append(fold)
            fold[1].append(p)
        else:
            fold = None
            out.append(p)
    flat = []
    for p in out:
        calls = [x[1] for x in p[1] if x[0] == "call"] if p[0] == "calls" else []
        if len(calls) > 1:
            flat.append(("calls", m.piece("group").inside(calls), p[2]))
        flat += [p] if p[0] != "calls" else p[1] if len(calls) < 2 or p[2] in m.s["ui"]["open"] else []
    return flat


def counts(add, gone):
    return ([[f"  +{add}", "add"]] if add else []) + ([[f"  -{gone}", "error"]] if gone else [])


def file(f, key, width, pad="  "):
    """One file that the turn changed: its row, and the change when it is open."""
    word, room = f.get("word"), width - 18 - len(pad)
    if f.get("from"):
        old, new, fitted = m.short(f["from"]), m.short(f["path"]), m.piece("short").fitted
        if os.path.dirname(old) and os.path.dirname(old) == os.path.dirname(new):
            new = os.path.basename(new)
        room = max(24, room + (12 if len(pad) > 2 else 3))
        new = fitted(new, max(room // 2, room - m.cells(old), min(m.cells(os.path.basename(new)) + 6, room - 16)))
        return [row([[pad + fitted(old, room - m.cells(new)), "soft"], [" to ", "side"], [new, "input"], *([] if len(pad) > 2 else [["  renamed", "side"]])])]
    out = [row([[pad + m.piece("short").fitted(m.short(f["path"]), room), "input"], *([[f"  {word}", "side"]] if word else []),
                *counts(f.get("add"), f.get("del"))], None, key if f.get("rows") else None)]
    if key in m.s["ui"]["open"]:
        out += m.piece("entry").block([m.piece("detail").diff(f["rows"], room + 12)], key, [[pad + "  ", "soft"]])
    return out


def draw(kind, it, key, width, live=False, place=None):
    is_open, fit = m.s["ui"]["open"], m.piece("wrap").spans
    if kind == "call":
        return m.entry(it, width, (), place)
    if kind == "name":
        return [row([["  ", "side"], [it, "tool"]])]
    if kind in ("thought", "wait"):
        return m.thought(it, key, width, live, place)
    if kind == "calls":
        return [row([["  ", "side"], *m.piece("window").cut(it, width - 4)], None, key)]
    if kind == "user":
        act = key if it.get("sent") else None  # it opens to what the model got
        rows = [row([["  ", "text"]] + s, "band", act) for s in fit([[it["text"].strip("\n"), "text bold"]], width - 4)]
        return rows + (m.piece("entry").block([m.piece("detail").output(it["sent"], width - 6)], key, [["    ", "soft"]]) if act in is_open else [])
    if kind == "text":
        return m.markdown(it["text"], width - 4, it["n"], [["  ", "text"]])
    if kind == "notice":
        side = [[m.piece("entry").SIDE, "border"]] if place else []
        return [row([["  ", "soft"], *side, *s]) for s in fit([[it["text"], "error" if it.get("error") else "soft"]], width - 6)]
    out = []
    if it.get("stopped"):
        out.append(row([["  You stopped this.", "soft"]]))
    some = [(f, ("file", (*key[1], i))) for i, f in enumerate(it.get("files") or []) if not own(f["path"])]
    for word in ("", "renamed", "deleted"):
        group = [(f, one) for f, one in some if (f.get("word") if f.get("word") in ("renamed", "deleted") else "") == word]
        if len(group) > (1 if word == "renamed" else 5):  # many are one row, which opens to all of them
            every = ("files", (*key[1], word))
            add, gone = sum(f.get("add") or 0 for f, _ in group), sum(f.get("del") or 0 for f, _ in group)
            out.append(row([["  ", "side"], *m.piece("entry").number(len(group), f"files {word or 'changed'}"), *(counts(add, gone) if not word else [])], None, every))
            out += [r for f, one in group for r in file(f, one, width, "    ")] if every in is_open else []
        else:
            out += [r for f, one in group for r in file(f, one, width)]
    if it.get("kept"):
        out.append({**row([["  mono restore ", "side"], [it["kept"], "input"], [" brings the old files back", "side"]]), "act": ("copy", "mono restore " + it["kept"], key)})
    for name in it.get("running") or []:
        out.append(row([["  " + m.cells(str(name), width - 22), "warn"], [" is still running", "side"]]))
    return out


def mark(it):
    """What must be equal for the same rows."""
    if not isinstance(it, dict):
        return it
    of = it.get("of") or it
    calls = of.get("calls") or ()
    return (it.get("text"), of.get("running"), of.get("ok"), of.get("done"), of.get("seconds"), of.get("event"),
            len(str(of.get("result") or "")), len(str(of.get("output") or "")), len(calls), sum(len(str(c.get("output") or "")) for c in calls),
            len(it["agent"]["items"]) if it.get("agent") else 0, len(it.get("kids") or ()), it.get("live"), len(it.get("same") or ()))


def transcript(width):
    ui = m.s["ui"]
    is_open = ui.setdefault("open", set())
    items, busy, way = place()
    path = way[-1]["id"] if way else ()
    face, kept = (width, ui.get("size"), path, m.s.get("edits")), ui.get("drawn")
    if not kept or kept["face"] != face or kept["items"] is not items:
        kept = ui["drawn"] = {"face": face, "items": items, "rows": {}, "past": (None, [])}
    rows, opened = [], [(k, repr(k)) for k in is_open]
    begin = next((i for i in range(len(items) - 1, -1, -1) if items[i]["kind"] == "user" or i and items[i - 1]["kind"] == "done"), 0)  # of the last turn
    if way:  # inside another agent: whose it is, instead of the message that began it
        rows.append(m.piece("entry").line([["  ", "soft"]], m.piece("entry").spans(way[-1]["text"], width - 4), ("up",)))
    what = begin, frozenset(is_open)
    if any(it.get("own") and it.get("running") for it in items[:begin]):
        kept["past"] = None, []  # it goes on while the agent answers
    if kept["past"][0] != what:  # the turns before the last one do not change any more
        old = [p for i, (turn, over) in enumerate(turns(items[:begin], False)) for p in parts(turn, over, path) if not (way and i == 0 and p[0] == "user")]
        kept["past"] = what, lay(rows, old, kept["rows"], opened, width)
    rows = kept["past"][1]
    now = [p for turn, over in turns(items[begin:], busy) for p in parts(turn, over, path) if not (way and begin == 0 and p[0] == "user")]
    over = lambda p: p[0] == "call" and p[1]["of"].get("own") and not p[1]["of"].get("running")
    newest = next((p for p in reversed(now) if not over(p) and (p[0] != "thought" or m.piece("thought").spent(p[1], p[2]))), None) if busy else None
    if newest and newest[0] == "call":  # the newest call or thought shows what comes out of it, until something else begins
        newest[1]["live"] = True
        m.piece("window").share([newest[1]])
    elif not busy:
        ui.update(windows={}, rooms={}, high={})
    late = items[-1] if items else None
    if m.s["agent"].get("busy") and late and (late["kind"] == "user" or late["kind"] == "try" and not late.get("running")):
        now.append(("wait", None, ("wait", (*path, late["n"]))))
    rows = lay(rows, now, kept["rows"], opened, width, newest)
    return still(rows, busy, (width, path, what[1], items[begin]["n"] if begin else 0))


def lay(rows, some, cache, opened, width, newest=None):
    """These rows and then those of some parts; what has not changed is taken from the cache."""
    rows, begun = list(rows), len(rows)
    for kind, it, key, spot, gap in m.group(some):
        of = it.get("of") or it if isinstance(it, dict) else {}
        moving = of.get("running") is True or isinstance(it, dict) and it.get("live") or kind == "wait" or kind == "thought" and (not it.get("done") or newest and key == newest[2])
        base = key[1][:-1] if kind == "call" else key[1]
        looks = sorted(text for k, text in opened if (k[1] if isinstance(k[1], tuple) else (k[1],))[:len(base)] == base) if opened else []
        if kind == "text":
            looks = sorted(text for k, text in opened if k[0] == "code" and k[1] == it["n"])
        live = bool(newest) and key == newest[2]
        sign = mark(it), tuple(looks), live, spot
        have = cache.get(key)
        if moving or not have or have[0] != sign:
            have = cache[key] = (sign, draw(kind, it, key, width, live, spot))
        if have[1]:
            rows += [row()] * (max(gap, len(rows) == begun) if rows else 0) + have[1]
    return rows


def still(rows, busy, what):
    """While work goes on the chat never gets shorter: where a window folded, empty rows wait for the next one. When the
    turn ends the last of them stay, so that the answer does not move."""
    ui = m.s["ui"]
    before = ui.get("tall")
    if not before or before[0] != what:
        tall = len(rows)
    elif busy:
        tall = max(len(rows), min(before[1], len(rows) + 12))
    else:
        tall = len(rows) + before[2]
    ui["tall"] = what, tall, tall - len(rows)
    return rows + [row()] * (tall - len(rows))
