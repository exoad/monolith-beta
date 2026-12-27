"""A small window on something that grows: the output of a call, code that is being written, a thought. It grows, then rolls."""
import time

ALONE, EACH, ALL, KEPT = 5, 3, 12, 3  # rows: one by itself, each of several calls, all together; what stays of a finished one
CALM = 0.25  # seconds between two steps of a thought


def leaves(one):
    """The calls inside this one that run now. An agent, or a script around agents, does not stream itself."""
    inside = one["kids"]
    if one["agent"]:
        last = next((x for x in reversed(one["agent"]["items"]) if x["kind"] == "try"), None)
        inside = m.piece("entry").entries(last, one["id"]) if last and last.get("running") else []
    if inside or one["agent"]:
        return [x for e in inside for x in leaves(e)]
    return [one] if one["of"].get("running") else []


def share(entries):
    """Gives every running call its rows; the newest get more. What a call got once is only ever made smaller."""
    rooms = m.s["ui"].setdefault("rooms", {})
    found = [x for e in entries for x in leaves(e)]
    left = ALL - min(ALL, len(found))
    for i, one in enumerate(sorted(found, key=lambda x: -(x["of"].get("started") or 0))):
        room = ALONE if len(found) == 1 else int(i < ALL)
        if len(found) > 1 and room and left:
            more = min(EACH - 1, left)
            room, left = room + more, left - more
        rooms[one["id"]] = min(room, rooms.get(one["id"], ALONE))


def news(it):
    """What came out so far, as colored lines."""
    if it.get("shape") and not it.get("running"):  # never its repr
        return m.piece("shape").columns(it["shape"]["rows"], 1000)
    lines = it.get("tail") or m.tail(it.get("output") or "", not it.get("running"))
    if lines:
        return [m.highlight(m.short(x), "output", "text") for x in lines[-ALONE:]]
    ran = [str(c.get("call") or "")[5:-2] for c in it.get("calls") or [] if c.get("name") == "run"]  # it prints nothing: the programs it starts
    return [m.piece("highlight").shell(m.short(x.replace('\\"', '"').replace("\\n", " ")), "text") for x in ran[-ALONE:]]


def kept(it, width):
    """The last rows of what a finished call gave; none when the row of its result says it all."""
    found, lines = m.piece("mention").shape(it), m.tail(it.get("output") or "", True)
    if found:
        return m.piece("shape").columns(found["rows"], width)
    return [cut(x, width) for x in news({"tail": [m.piece("short").cut(m.short(x), width) for x in lines[-KEPT:]]})] if len(lines) > 1 else []


def written(it):
    """The last lines of its code."""
    code = str(it.get("code") or "").replace("\t", "    ").split("\n")
    return [s for x, s in zip(code, m.piece("highlight").lines(code)) if x.strip()][-ALONE:]


def window(one, width):
    """The rows of a call to show now, at most as many as it was given. Read ten times a second."""
    ui, it, now = m.s["ui"], one["of"], time.monotonic()
    w = ui.setdefault("windows", {}).setdefault(one["id"], {"at": 0.0, "old": [], "new": [], "code": False, "running": True})
    if it.get("writing"):
        if now - w["at"] >= 0.1:
            w.update(at=now, code=True, new=written(it))
    elif now - w["at"] >= 0.1 or not it.get("running") and w["running"]:
        if w["code"]:  # it was written before our eyes: what comes out rolls in after the code, unless the row says it all
            w.update(code=False, old=[] if m.piece("entry").plain(one) else written(it) or w["new"], new=[])
        fresh = news(it)
        if len(fresh) < len(w["new"]):  # another program began
            w["old"] = (w["old"] + w["new"])[-ALONE:]
        w.update(at=now, new=fresh, running=bool(it.get("running")))
    room = ui.get("rooms", {}).get(one["id"], 0)
    return [cut(x, width) for x in (w["old"] + w["new"])[-room:]] if room else []


def prose(key, text, width, done):
    """The last rows of a text that is being written, wrapped at words. It moves up a row at a time, a few times a second."""
    now = time.monotonic()
    w = m.s["ui"].setdefault("windows", {}).setdefault((key, width), {"at": 0.0, "read": 0, "past": [], "count": 0, "shown": 0, "rows": []})
    if now - w["at"] < CALM and not (done and w["at"] >= 0 and w["shown"] == 0):
        return w["rows"]
    wrap = lambda part: [part[a:b] for a, b in m.wrap(part, width) if part[a:b].strip()]
    ends = text.rfind("\n") + 1
    if ends > w["read"]:  # whole paragraphs do not change any more
        fresh = [r for part in text[w["read"]:ends].split("\n") for r in wrap(part)]
        w.update(read=ends, past=(w["past"] + fresh)[-200:], count=w["count"] + len(fresh))
    last = text[w["read"]:]
    word = len(last) - last.rfind(" ")  # not finished: it waits, unless the script has no spaces
    last = last if done or not last or last[-1].isspace() or word > 40 else last[:max(last.rfind(" "), 0)]
    rows = w["past"] + wrap(last.rstrip())
    total = w["count"] + len(rows) - len(w["past"])
    behind = total - w["shown"]
    shown = w["shown"] + (max(1, -(-behind // 5)) if behind > 0 else 0)
    cut_off = total - shown
    w.update(at=now, shown=shown, rows=(rows[:-cut_off] if cut_off else rows)[-min(ALONE, shown):] if shown else [])
    return w["rows"]


def cut(spans, width):
    out = []
    for text, style in spans:
        size = m.cells(text)
        if size > width:
            return out + [[m.cells(text, width), style]]
        out.append([text, style])
        width -= size
    return out
