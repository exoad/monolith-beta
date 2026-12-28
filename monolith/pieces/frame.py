"""One pass of the screen: read what the user did, lay everything out, send what changed."""
import time

START = dict(open=set, zones=list, mouse=None, over=None, hover=None, tick=0, list=None, say=None, top=0, limit=0, follow=True, aim=None,
             up=False, blank=0, seen=0, rest=b"", came=0.0, dirty=True, marked=None, picked=None, drag=None, light=None, path=list, ask=None, typed=0.0, splash=None, called=None, easing=False, **{"from": dict})
WHOLE = 9999  # the column at the end of a row that is selected with the keys


def frame(do=None, *args):
    """frame() is one pass, and gives the seconds until the next one if nothing happens; frame("draw", w, h) -> (grid, caret) only lays out; frame("event", event); frame("expand")."""
    ui = m.s.setdefault("ui", {})
    for name, value in START.items():
        if name not in ui:
            ui[name] = value() if isinstance(value, type) else value
    m.composer("get")
    if do:
        ui["looks"] = ui.get("looks") if do != "draw" else None  # whatever size was asked for, the next pass draws the real one
        return {"draw": layout, "event": event, "expand": expand}[do](ui, *args)
    one_pass(ui, m.term("read") or b"")
    return pause(ui, m.s["agent"], time.monotonic())


def pause(ui, agent, now):
    """How long nothing will change by itself. Without anything that moves or ends the program sleeps until a key or news."""
    if ui["dirty"] or ui["aim"] is not None:
        return 0.016
    if agent["busy"] or ui["light"] or (m.s.get("user") or agent)["busy"]:
        return 0.03
    if ui["rest"] or m.term("late"):
        return 0.08
    ends = [ui["say"][1]] if ui["say"] else []
    ends += [ui["edit"]["unsaved"] + 1] if ui["edit"]["unsaved"] else []
    ends += [ui["splash"]["next"]] if ui["splash"] else []
    if m.s.get("changed") or (ui.get("alive") or [()])[-1]:  # a changed piece may show a clock; a program may end
        ends.append(now + 3)
    return max(0.01, min(ends, default=now + 3600) - now)


def one_pass(ui, data):
    if data or ui["rest"]:
        ui["came"] = time.monotonic() if data else ui["came"]  # over a slow line the rest of a key may come a little later than its esc
        found, ui["rest"] = m.keys(ui["rest"] + data, not data and time.monotonic() - ui["came"] > 0.05)
        for one in found:
            event(ui, one)
            ui["dirty"] = True
    agent, now = m.s["agent"], time.monotonic()
    works = agent["busy"] or bool(m.s.get("user") and m.piece("user")._working())
    ui["tick"] = int(now * 10) if works else ui["tick"]
    if ui["say"] and ui["say"][1] < now:
        ui["say"] = None
    size, e = m.term("size"), ui["edit"]
    looks = (size, m.s.get("version"), agent["id"], works, len(agent["queue"]), bool(agent.get("question")), ui["say"], ui["tick"],
             int(now * 25) if ui["light"] or works or ui["splash"] and now >= ui["splash"]["next"] else int(now / 3))
    if e["unsaved"] and now - e["unsaved"] > 1:
        e["unsaved"] = 0.0
        m.save_draft(m.composer("unsent"))
    if m.term("late"):  # a slow connection: the next picture waits until it has taken the last one, the keys do not
        return
    if looks == ui.get("looks") and not ui["dirty"] and ui["aim"] is None:
        return
    whole = size != (ui.get("looks") or [None])[0]
    if agent["id"] != ui.get("chat"):  # another chat: begin at its end
        ui.update(chat=agent["id"], path=[], rows_now=None, top=0, limit=0, follow=True, up=False, blank=0, aim=None, marked=None, picked=None, seen=0)
        for item in agent["items"]:
            if item["kind"] == "user" or item.get("own"):
                m.composer("remember", item.get("text") or "/" + item["code"])
    same = looks[:-1] == (ui.get("looks") or ())[:-1] and not (ui["dirty"] or ui["splash"] or ui["easing"]) and ui["aim"] is None
    ui.update(looks=looks, dirty=False)
    m.scroll("step")
    m.draw("send", *(lights(ui) if same else layout(ui, *size)), whole)  # mostly only the lights have moved


# ---- layout ----

def layout(ui, W, H):
    g, agent = m.draw("grid", W, H), m.s["agent"]
    x, w, ui["size"] = 0, max(8, W), (W, H)
    lines = m.composer("height", w - 4, max(1, H // 3))
    y = max(0, H - lines - 2)  # the upper edge of the text box
    waiting = list(agent["queue"])[-3:]
    asked = len(question(ui, agent, w - 4, y - 1)) + 1 if asking(ui, agent) else 0  # a question must not hide the end of the chat
    h = max(1, y - asked - len(waiting) - 1)
    ui.update(width=w, height=h, zones=[], chat_at=(x, 0, w, h), easing=False)
    if agent["items"]:
        rows = chat(ui, w)
        m.scroll("fit", rows, h)
    else:
        rows = []
        ui.update(rows_now=rows, rows_width=w, top=0, limit=0, follow=True, aim=None)
    paint(ui, g, rows, x, 0, w, h)
    cover(ui, g, x, 0, w, h)
    for i, text in enumerate(waiting):
        text, yy = " ".join(text.split()), y - asked - len(waiting) + i
        text = text if len(text) < w - 9 else text[:w - 11] + "…"
        m.draw("put", g, m.draw("put", g, x + 2, yy, "next: ", "soft"), yy, text, "soft")
    caret, *where = box(ui, g, agent, x, y, w, lines)
    point(ui)
    ui["page"] = g, caret, where
    return lights(ui)


def lights(ui):
    """The page with what moves on it by itself: the light around the box, and the one that passes over a word."""
    g, caret, (x, y, w, h) = ui["page"]
    g, now = [row[:] for row in g], time.monotonic()  # whoever draws on it does not draw on the page that is kept
    light(ui, g, x, y, w, h, m.s["agent"]["busy"] or bool(m.s.get("user") and m.piece("user")._working()))
    for i in ui["shimmers"]:
        g[i] = [cell if cell[1][:8] != "shimmer:" else (cell[0], glint(cell[1], now), cell[2]) for cell in g[i]]
    return g, caret


def glint(style, now):
    """The style of one letter now; what follows its color, such as bold, stays."""
    name, _, more = style.partition(" warn")
    return m.piece("draw").shimmer(int(name[8:]), now) + more


def cover(ui, *args):
    """The splash is only a picture: when it fails, the chat is there."""
    try:
        m.splash(*args)
    except Exception:
        ui["splash"] = None


def chat(ui, w):
    """The rows of the chat. When something in it cannot be drawn, what was opened last is closed again; the program goes on."""
    try:
        rows = m.transcript(w)
        ui["opened"] = set(ui["open"])
        return rows
    except Exception as error:
        ui["say"] = "This cannot be shown: %s" % (str(error).split("\n")[0] or type(error).__name__), time.monotonic() + 6
        ui["open"] = set(ui.get("opened") or ())
    try:
        return m.transcript(w)
    except Exception:
        return ui.get("rows_now") or [{"spans": [["  The chat cannot be shown. /quit and start with mono --safe.", "error"]], "bg": None, "act": None}]


def paint(ui, g, rows, x, y, w, h):
    """The part of the chat that is on the screen."""
    ui["zones"].append((0, y, len(g[0]), y + h, "chat", None))
    hover = None
    if ui["mouse"] and not ui["list"] and not ui["drag"]:
        hover = under(ui, rows, *ui["mouse"])
    if hover != ui["hover"]:
        ui.update(hover=hover, dirty=True)
    first, last = sorted(ui["picked"]) if ui["picked"] else ((-1, 0), (-1, 0))
    chosen = next((i for i, row in enumerate(rows) if row.get("act") == ui["marked"]), None) if ui["marked"] else None  # its first row only
    ui["marked"] = None if chosen is None else ui["marked"]
    ui["near"] = chosen is not None and any(row.get("act") == ui["marked"] for row in rows[ui["top"]:ui["top"] + h])
    face, (old, before) = (w, m.s.get("edits")), ui.get("painted") or (None, {})
    ui["shimmers"] = []
    ui["painted"] = face, {}  # {id: (row, its cells)}: a row that stays as it is, here or on another line, is not painted again
    for i, row in enumerate(rows[ui["top"]:ui["top"] + h], ui["top"]):
        yy, at = y + i - ui["top"], x
        lit = hover is not None and row.get("act") == hover
        plain = not (lit or i == chosen or first[0] <= i <= last[0])
        if plain and old == face and id(row) in before:
            ui["painted"][1][id(row)] = before[id(row)]
            g[yy] = before[id(row)][1][:]
            continue
        if any(span[1].startswith("shimmer") for span in row["spans"]):  # its light moves: never kept
            ui["shimmers"].append(yy)
            plain = False
        if row.get("bg"):
            m.draw("fill", g, x, yy, w, 1, row["bg"])
        for span in row["spans"]:
            at = m.draw("put", g, at, yy, span[0], span[1], span[2] if len(span) > 2 else None, x + w)
        if lit:
            lift(g[yy], x, x + w)
        if i == chosen:
            lift(g[yy], x, x + w, True)
        text = "".join(span[0] for span in row["spans"])
        if first[0] <= i <= last[0] and not edge(text):
            a = max(first[1] if i == first[0] else 0, len(text) - len(text.lstrip()))
            for c in range(x + a, min(at, x + last[1] if i == last[0] else at)):
                g[yy][c] = g[yy][c][0], g[yy][c][1].replace("hint", "soft").replace("border", "soft"), "band"
        if plain:
            ui["painted"][1][id(row)] = row, g[yy][:]
    ui["link"] = named(ui, rows, *ui["mouse"]) if ui["mouse"] and not ui["list"] and not ui["drag"] else None
    if ui["link"] and ui["link"][3]:
        line = g[ui["mouse"][1]]
        line[x + ui["link"][1]:x + ui["link"][2]] = [(c, style + " underline", ground) for c, style, ground in line[x + ui["link"][1]:x + ui["link"][2]]]


def edge(text):
    """True for a row that only draws the upper or lower edge of a block."""
    return bool(text.strip()) and not text.strip(" ▄▀")


def lift(row, a, b, chosen=False):
    """Under the mouse a row gets the ground of what is opened; chosen with a key it gets the band, and is bold."""
    for i in range(a, b):
        if row[i][2] in ("base", "opened") or chosen:
            row[i] = row[i][0], row[i][1].replace("hint", "soft").replace("border", "soft") + " bold" * chosen, "band" if chosen and row[i][2] != "band" else "opened"


def under(ui, rows, mx, my):
    """What the row at this place in the chat does."""
    x, y, w, h = ui["chat_at"]
    i, column = my - y + ui["top"], mx - x
    if y <= my < y + h and 0 <= i < len(rows) and 0 <= column < w:
        return rows[i].get("act")


def named(ui, rows, mx, my):
    """The file whose name stands at this place in the chat."""
    x, y, w, h = ui["chat_at"]
    i = my - y + ui["top"]
    return m.link(rows[i], mx - x) if y <= my < y + h and 0 <= i < len(rows) else None


def asking(ui, agent):
    """Is a question waiting? It comes before help and code; a list that helps to type stays open below it."""
    waiting = agent.get("question")
    if not waiting or waiting.get("answer") is not None:
        ui["ask"] = None
        return False
    if not ui.get("ask") or ui["ask"]["for"] is not waiting:
        ui["ask"] = {"for": waiting, "since": time.monotonic(), "yes": answers(waiting)[0][0] if "choices" in waiting else False, "chosen": False, "top": 0, "seen": 0, "whole": False, "width": 0}
    return True


def answers(waiting):
    """(answer, how it is shown): yes and no, or the choices of the agent; for an open question none is ready."""
    if "choices" not in waiting:
        return [(True, "y yes"), (False, "n no")]
    return [(c, f"{i} {' '.join(c.split())}") for i, c in enumerate(waiting["choices"], 1)] or [(None, "")]


def question(ui, agent, w, most):
    """The question and its answers. When it does not fit it scrolls, and says how much is left."""
    ask, text = ui["ask"], str(agent["question"]["text"]).strip()
    ready, own = answers(agent["question"]), "choices" in agent["question"]
    last = len(ready) + (ready[0][0] is not None) if own else 1  # the rows below the question
    lines, room = [text[a:b] for a, b in m.wrap(text, w)], max(1, most - last)
    if len(lines) > room:
        room = max(1, room - 1)
    if ask["width"] != w:  # other rows: what was read before does not count
        ask.update(width=w, seen=0, whole=False, top=0)
    ask["top"] = top = max(0, min(ask["top"], len(lines) - room))
    fits = room + (len(lines) > room) + last <= most
    if fits and top <= ask["seen"]:
        ask["seen"] = max(ask["seen"], top + room)
    ask.update(whole=ask["whole"] or ask["seen"] >= len(lines), page=room)
    out = [([[line, "warn"]], None) for line in lines[top:top + room]]
    if len(lines) > room:
        left = len(lines) - top - room
        more = "%d more line%s · <PageDown> to read on" % (left, "" if left == 1 else "s") if left else "This is the end · <PageUp> to go back"
        if m.draw("width", more) > w:
            more = "%d more · <PageDown>" % left if left else "<PageUp> to go back"
        out.append(([[more, "soft"]], None))
    if own:
        for answer, label in ready if ready[0][0] is not None else ():
            on = ask["yes"] == answer
            label = label if m.draw("width", label) < w - 2 else m.cells(label, w - 3)
            out.append(([["  ", "soft"], [label, "chosen text bold" if on else "soft"]], ("answer", answer)))
        out.append(([["  ", "soft"], ["number or your own words, then <CR>" if ready[0][0] is not None else "write your answer, then <CR>", "soft"]], None))
        return out[-max(1, most):]
    row = []
    for answer, label in ready:
        on = ask["yes"] == answer
        row += [["  ", "soft"], [label, "chosen text bold" if on else "soft"], ["   ", "soft"]]
    row.append(["<Tab> to choose, then <CR>" if ui["edit"]["text"] else "y or n, then <CR>", "soft"])
    return (out + [(row, "answer")])[-max(1, most):]


def box(ui, g, agent, x, y, w, lines):
    """The text box. Inside is only text; a list or a question grows out of its upper edge; short facts sit in the edges."""
    put, zones, foot = (lambda *p: m.draw("put", g, *p)), ui["zones"], y + lines + 1
    rows = question(ui, agent, w - 4, y - 1) if asking(ui, agent) else []
    if ui["list"]:
        helps = m.menu("rows", w - 4, y - 1 - len(rows) - bool(rows))
        rows += [None] * bool(rows and helps) + helps
    top = y - len(rows) - 1 if rows else y
    m.draw("fill", g, x, top, w, foot - top + 1, "base")
    put(x, top, "╭" + "─" * (w - 2) + "╮", "border")
    for i in range(top + 1, foot):
        put(x, i, "│", "border")
        put(x + w - 1, i, "│", "border")
    put(x, foot, "╰" + "─" * (w - 2) + "╯", "border")
    zones.append((x, top, x + w, foot + 1, "box", None))
    for i, one in enumerate(rows, top + 1):
        if one is None:
            put(x, i, "├" + "─" * (w - 2) + "┤", "border")
            continue
        (spans, number), at = one, x + 2
        if number != "answer" and any(style.startswith("chosen") for _, style in spans):
            m.draw("fill", g, x + 1, i, w - 2, 1, "band")
        for text, style in spans:
            at = put(at, i, text, style, "band" if style.startswith("chosen") else None, x + w - 2)
        if number == "answer":
            zones += [(x + 2, i, x + 12, i + 1, "answer", True), (x + 12, i, x + 21, i + 1, "answer", False)]
        elif number is not None:
            zones.append((x + 1, i, x + w - 1, i + 1, *(number if isinstance(number, tuple) else ("entry", number))))
    if rows:
        put(x, y, "├" + "─" * (w - 2) + "┤", "border")
    caret = m.composer("draw", g, x + 2, y + 1, w - 4, lines)
    zones.append((x + 1, y + 1, x + w - 1, foot, "text", (x + 2, y + 1)))

    left, right = (ui["link"][0], "") if ui["link"] else m.status(w)  # the whole path of the name under the mouse
    if right:
        put(x + w - 4 - m.draw("width", right), foot, " " + right + " ", "soft")
    room = w - 6 - (m.draw("width", right) + 3 if right else 0)
    if room > 4:
        name = left.partition(" · ")[0]  # too narrow: first the folder is cut, then the middle of the name of the model
        left = left if m.draw("width", left) <= room else left[:room - 1] + "…" if len(name) < room else m.piece("entry").middle(name, room)
        put(x + 2, foot, " " + left + " ", "soft")
    note, style, act = facts(ui, agent)
    if note:
        note = note[:w - 8]
        at = x + w - 4 - m.draw("width", note)
        put(at, top, " " + note + " ", style)
        zones.append((at, top, x + w - 2, top + 1, act or "box", None))
    return caret, x, top, w, foot - top + 1


def facts(ui, agent):
    """The one thing to say on the upper edge: (text, style, what a click does)."""
    if ui["say"]:
        return ui["say"][0], "soft", None
    if note := m.menu("hint"):
        return note, "soft", None
    if not ui["follow"] and ui["limit"] > ui["top"] and agent["items"] and not ui["list"]:
        new = sum(item["kind"] in ("user", "text") for item in agent["items"][ui["seen"]:])
        return ("%d new message%s" % (new, "" if new == 1 else "s"), "add", "latest") if new > 0 else ("jump to latest", "soft", "latest")
    names = [] if agent["busy"] or ui["list"] else programs(ui, agent)
    if names:
        more = " and %d more" % (len(names) - 1) if len(names) > 1 else ""
        return names[0] + more + " still running · /stop ends " + ("them" if more else "it"), "soft", None
    return "", "", None


def programs(ui, agent):
    """The programs that the last finished turn left running and that still run; looked up every three seconds."""
    last = next((item for item in reversed(agent["items"]) if item["kind"] == "done"), {})
    if not last.get("running"):
        ui["alive"] = None
        return []
    now, (then, turn, names) = time.monotonic(), ui.get("alive") or (0, None, [])
    if now - then > 3 or turn != last["n"]:
        names = [name if len(name) <= 32 else name[:31] + "…" for name in m.programs()]
        ui["alive"] = now, last["n"], names
    return names


def light(ui, g, x, y, w, h, busy):
    """While the agent works, a soft light goes all the way around the box in three seconds, slower on a wide screen, a row counting as two columns.
    It starts softly. When the work ends it finishes its side, slows down and fades."""
    now, lamp = time.monotonic(), ui["light"]
    if not lamp and not busy or not m.piece("draw").colors():
        return
    sides = [w - 1, 2 * (h - 1), w - 1, 2 * (h - 1)]
    way = sum(sides)
    if not lamp:
        lamp = ui["light"] = {"at": 0.0, "power": 0.0, "then": now, "end": None}
    passed, lamp["then"] = min(0.2, now - lamp["then"]), now
    if busy:
        lamp.update(at=(lamp["at"] + passed / max(3, way / 75)) % 1, power=min(1.0, lamp["power"] + passed / 0.8), end=None)
    else:
        if not lamp["end"]:
            place, corner = lamp["at"] * way, 0
            for side in sides:
                corner += side
                if corner > place:
                    break
            go = max(corner - place, way / 8) / way
            lamp["end"] = now, lamp["at"], go, max(1.0, min(1.8, 6 * go)), lamp["power"]
        since, start, go, lasts, power = lamp["end"]
        part = (now - since) / lasts
        if part >= 1:
            ui.update(light=None, dirty=True)
            return
        lamp.update(at=(start + go * (1 - (1 - part) ** 2)) % 1, power=power * min(1, (1 - part) * lasts))
    head, at = lamp["at"] * way, 0
    for cx, cy, dx, dy, count, size in ((x, y, 1, 0, w - 1, 1), (x + w - 1, y, 0, 1, h - 1, 2), (x + w - 1, y + h - 1, -1, 0, w - 1, 1), (x, y + h - 1, 0, -1, h - 1, 2)):
        for i in range(count):
            shine = lamp["power"] * (1 - (head - at) % way / 36)
            at += size
            if shine > 0.1:
                level, row = 1 if shine > 0.8 else 2 if shine > 0.58 else 3 if shine > 0.34 else 4, cy + i * dy
                if 0 <= row < len(g) and cx + i * dx < len(g[0]):
                    c, _, ground = g[row][cx + i * dx]
                    g[row][cx + i * dx] = c, "glow%d" % level, ground


# ---- what the user does ----

def point(ui):
    """What is under the mouse: (kind, value)."""
    over = None
    if ui["mouse"]:
        x, y = ui["mouse"]
        over = next(((zone[4], zone[5]) for zone in reversed(ui["zones"]) if zone[0] <= x < zone[2] and zone[1] <= y < zone[3]), None)
    ui["over"] = over
    return over or (None, None)


def write(do, *args):
    used = m.composer(do, *args)
    m.menu("typed")
    return used


def event(ui, one):
    kind = one[0]
    if kind in ("text", "paste", "key", "down", "wheel"):
        ui["called"] = None
    if kind in ("text", "paste", "key"):
        mine = kind == "key" and one[1] in ("shift+up", "shift+down", "ctrl+c", "super+c", "esc")
        ui.update(say=None, picked=ui["picked"] if mine else None)
    if kind in ("text", "paste"):
        ui["last"] = None  # ctrl+c, some words, ctrl+c is not ctrl+c twice
    if kind == "key":
        press(ui, one[1])
    elif kind == "text":
        letters(ui, one[1])
    elif kind == "paste":
        ui["typed"] = time.monotonic()
        if ui["ask"]:
            ui["ask"]["chosen"] = False
        write("paste", one[1])
    elif kind == "deep":  # the terminal shows 24 bit colors: draw everything again in them
        ui.update(deep=True, looks=None)
    elif kind == "focus":
        ui["mouse"] = ui["mouse"] if one[1] else None
    else:
        ui["mouse"] = one[1], one[2]
        pointer(ui, kind, one[1], one[2], one[3] if len(one) > 3 else 0)


def free(ui):
    """May enter alone answer the question? Not while someone writes: only with an empty box, no key in the last
    one and a half seconds, and after the question was there long enough to be noticed."""
    now = time.monotonic()
    return not ui["edit"]["text"] and now - ui["typed"] > 1.5 and now - ui["ask"]["since"] > 0.7


def letters(ui, text):
    if ui["ask"]:
        ui["ask"]["chosen"] = False
    ui.update(typed=time.monotonic(), marked=None)
    write("type", text)


def answer(ui, yes):
    """Give the answer. Nothing is allowed before the whole question was on the screen."""
    if yes is True and not ui["ask"]["whole"]:
        ui["say"] = "<PageDown> to read on. Yes needs the whole question.", time.monotonic() + 5
        return False
    m.answer(yes)
    return True


def reply(ui, name):
    """A key while a question waits. False when it is not for the question."""
    ask, e, ways = ui["ask"], ui["edit"], ("tab", "shift+tab") if ui["edit"]["text"] else ("tab", "shift+tab", "left", "right")
    word = e["text"].strip().lower()
    if "choices" in ask["for"]:
        ready = [one for one, _ in answers(ask["for"])]
        if name in ("tab", "shift+tab") or name in ("up", "down") and not word and ask["whole"]:
            ask.update(yes=ready[(ready.index(ask["yes"]) + (1 if name in ("tab", "down") else -1)) % len(ready)], chosen=True)
            return True
        known = word in map(str, range(1, len(ready) + 1)) and ask["yes"] is not None
        if name == "enter" and word and not ask["chosen"] and not e["text"][:e["pos"]].endswith("\\") and not m.menu("code", e["text"]):
            answer(ui, ready[int(word) - 1] if known else e["text"].strip())
            write("clear")
            return True
        if name == "enter" and ask["yes"] is None:
            return not word
    if name == "up" and "choices" not in ask["for"] and ask["whole"] and not e["text"]:
        mark(ui, -1)  # what it asks about can be opened first
    elif name in ways and "choices" not in ask["for"]:
        ask.update(yes=not ask["yes"] if name not in ("left", "right") else name == "left", chosen=True)
    elif name in ("pageup", "pagedown") or name in ("up", "down") and not e["text"] and not ask["whole"]:
        ask["top"] = max(0, ask["top"] + max(1, ask["page"] - 1) * (1 if name.endswith("down") else -1))
    elif name == "enter" and ask["chosen"]:
        answer(ui, ask["yes"])
    elif name == "enter" and word in ("y", "yes", "n", "no"):
        if answer(ui, word[0] == "y"):
            write("clear")
    elif name == "enter" and free(ui):
        answer(ui, ask["yes"])
    else:
        return name == "enter" and not e["text"]
    return True


def press(ui, name):
    agent, e = m.s["agent"], ui["edit"]
    before = ui.get("last")
    before = (*before[:2], None) if before and time.monotonic() - before[1] < 2 else None
    ui["last"] = name, time.monotonic(), before
    if ui["list"] and m.menu("key", name):
        return
    if ui["marked"] and chosen(ui, name):
        return
    if asking(ui, agent) and reply(ui, name):
        return
    ui["typed"] = time.monotonic()
    if name in ("ctrl+c", "super+c") and m.composer("picked"):
        m.copy(m.composer("picked"))
    elif name in ("ctrl+c", "super+c", "esc") and ui["picked"] and WHOLE in (ui["picked"][0][1], ui["picked"][1][1]):  # with the keys
        if name != "esc":
            m.copy(selection(ui, ui["picked"]))
        ui.update(picked=None, last=None)
    elif name == "ctrl+c":
        leave(ui, e, before and before[0] == name)
    elif name == "ctrl+d" and not e["text"]:
        m.s["quit"] = True
    elif name == "enter":
        if e["text"][:e["pos"]].endswith("\\") and not m.menu("code", e["text"]):  # a backslash before enter: a new line
            e["mark"] = e["pos"] - 1
            write("type", "\n")
        elif e["text"].strip():
            send(ui, e)
    elif name == "tab" and e["text"][:1] == "/" and not e["text"][:e["pos"]].rpartition("\n")[2].strip():
        write("type", "    ")
    elif name in ("tab", "shift+tab"):
        mark(ui, 1 if name == "tab" else -1)
    elif name in ("alt+up", "alt+down"):
        message(ui, 1 if name == "alt+down" else -1)
    elif name in ("shift+up", "shift+down") and not e["text"]:
        pick(ui, 1 if name == "shift+down" else -1)
    elif name == "up" and not e["text"] and agent["queue"]:
        with m.s["lock"]:
            text = agent["queue"].pop() if agent["queue"] else ""
        write("set", text)
    elif name == "esc":
        ui["picked"] = e["mark"] = None
        if ui["path"]:
            m.act(("up",))
        elif (m.s.get("user") or agent)["busy"] or agent["busy"]:  # first the user's own, and with it the work it waits for
            who = m.s["user"] if (m.s.get("user") or {}).get("busy") else agent
            with m.s["lock"]:
                waiting, who["queue"][:] = "\n\n".join(who["queue"]), []
            m.stop(who)
            m.piece("menu").give_back(waiting)
    elif name == "ctrl+o" and not m.composer("key", name):  # there it opens a paste
        expand(ui)
    elif name == "ctrl+l":
        ui["looks"] = None
    elif name in ("pageup", "pagedown"):
        m.scroll("by", max(1, ui["height"] - 2) * (1 if name == "pagedown" else -1))
    elif name in ("shift+home", "ctrl+home") or name == "home" and not e["text"]:
        m.scroll("home")
    elif name in ("shift+end", "ctrl+end") or name == "end" and not e["text"]:
        m.scroll("end")
    else:
        write("key", name)


def leave(ui, e, twice):
    """ctrl+c clears the text; twice quits, and then the cleared text is the draft for next time."""
    if twice:
        if not e["text"] and ui.get("cleared"):
            m.composer("set", ui["cleared"])
        m.s["quit"] = True
        return
    ui["cleared"] = m.composer("unsent")
    m.composer("remember", ui["edit"]["kept"])
    m.composer("remember", ui["cleared"])
    ui["edit"].update(kept="", before="")
    if e["text"]:
        write("clear")
    ui["marked"] = None
    ui["say"] = "Press <C-c> again to quit.", time.monotonic() + 2


def send(ui, e):
    text = m.composer("get").strip("\n")
    if text.strip() == ".." and ui["path"]:
        write("clear")
        return m.act(("up",))
    if text.strip() in ("exit", "quit"):
        write("clear")
        m.s["quit"] = True
        return
    if m.menu("code", text):
        return m.menu("run")
    if "{" in e["text"]:
        try:
            text = m.piece("user")._message(e)
        except Exception as error:  # such as an index that is not there: the text stays
            return m.piece("menu").say(f"{type(error).__name__}: {error}")
    m.send(text)
    m.composer("remember", text)
    write("clear")
    e.update(undo=[], redo=[], unsaved=0.0)
    if e["kept"]:  # an earlier message was sent again: what was being written before comes back
        write("set", e["kept"])
        e["kept"] = ""
    m.save_draft(m.composer("get"))
    m.scroll("end")


def stops(ui):
    """{act: its first row} for all that can be chosen, from top to bottom."""
    out = {}
    for i, row in enumerate(ui.get("rows_now") or []):
        if row.get("act"):
            out.setdefault(row["act"], i)
    return out


def begins(rows):
    """The first row of each message of the user."""
    return [i for i, row in enumerate(rows) if row.get("bg") == "band" and not (i and rows[i - 1].get("bg") == "band")]


def view(ui):
    """(the row on top, where the screen is going, and the first one below the screen)."""
    top = ui["top"] if ui["aim"] is None else ui["aim"]
    return top, top + ui["height"]


def mark(ui, way):
    """tab: choose the next thing, wherever it is."""
    can, (top, end) = stops(ui), view(ui)
    if not can:
        return
    acts = list(can)
    if ui["marked"] in can:
        ui["marked"] = acts[max(0, min(len(acts) - 1, acts.index(ui["marked"]) + way))]
    else:
        near = [act for act in acts if top <= can[act] < end] or acts
        ui["marked"] = near[0 if way > 0 else -1]
    i = can[ui["marked"]]
    if not top <= i < end:
        m.scroll("by", i - top - ui["height"] // 2)


def walk(ui, way):
    """up and down while something is chosen: to what stands next on the screen, else read on, a few rows at a time."""
    can, (top, end) = stops(ui), view(ui)
    left = max((i for i, row in enumerate(ui["rows_now"]) if row.get("act") == ui["marked"]), default=0) - end + 1
    if way > 0 and left > 0:  # what is open goes on below the screen
        return m.scroll("by", min(3, left))
    here = can.get(ui["marked"], -1)
    if not top <= here < end:
        here = top - 1 if way > 0 else end
    found = [(i, act) for act, i in can.items() if (i - here) * way > 0]
    i, act = (min if way > 0 else max)(found, default=(None, None), key=lambda x: x[0])
    if i is None or not top - 3 <= i < end + 3:
        return m.scroll("by", 3 * way)
    ui["marked"] = act
    if not top <= i < end:
        m.scroll("by", i - top if i < top else i - end + 1)


def message(ui, way):
    """The next message of the user above or below goes to the top of the screen."""
    top, found = view(ui)[0], begins(ui.get("rows_now") or [])
    to, ui["marked"] = next((i for i in found[::way] if (i - top) * way > 0), None), None
    m.scroll("by", to - top) if to is not None else m.scroll("home" if way < 0 else "end")


def pick(ui, way):
    """shift with up and down: select whole rows of the chat, from the chosen one or from the edge of the screen."""
    rows, (top, end) = ui.get("rows_now") or [], view(ui)
    seen = [i for i in range(top, min(end, len(rows))) if rows[i]["spans"]]
    if not seen:
        return
    if ui["picked"]:
        first, last = ui["picked"][0][0], max(0, min(len(rows) - 1, ui["picked"][1][0] + way))
    else:
        first = last = next((i for i in seen if rows[i].get("act") == ui["marked"] is not None), seen[0 if way > 0 else -1])
    ui.update(marked=None, picked=((first, 0), (last, WHOLE)) if last >= first else ((first, WHOLE), (last, 0)))
    if not top <= last < end:
        m.scroll("by", way)


def held(ui):
    """The text of what is chosen: the row, or all that stands open under it."""
    mine = [i for i, row in enumerate(ui["rows_now"]) if row.get("act") == ui["marked"]]
    if ui["marked"][0] == "copy":
        return ui["marked"][1]
    inside = [i for i in mine if ui["rows_now"][i].get("bg")] or mine
    return selection(ui, ((inside[0], 0), (inside[-1], WHOLE)))


def chosen(ui, name):
    """A key while something in the chat is chosen. False when it is not for that."""
    act = ui["marked"]
    if name == "esc":
        ui["marked"] = None
    elif name == "ctrl+c" and (ui["last"][2] or ("",))[0] != "copied":
        m.copy(held(ui))
        ui["last"] = "copied", time.monotonic(), None
    elif ui["edit"]["text"]:
        return False
    elif name in ("up", "down"):
        walk(ui, 1 if name == "down" else -1)
    elif name == "enter" or name == "right" and act not in shown(ui) or name == "left" and act in shown(ui):
        act_on(ui, act)
    elif name == "left" and ui["path"]:
        m.act(("up",))
    else:
        return name in ("left", "right")
    return True


def shown(ui):
    return {("open", key) for key in ui["open"]}


def act_on(ui, act):
    """Open, close or go in. What opens stays in its place, and closing brings that place back."""
    i = stops(ui).get(act)
    if act[0] == "open" and i is not None:
        y = i - ui["top"]
        if not 0 <= y < ui["height"]:
            y = ui["from"].get(act, 0)
        ui["from"][act] = y
        ui["pin"] = act, i, y
    m.act(act)


def expand(ui):
    """Open all there is in the turn of what is chosen, or in every turn; when something is open there, close it."""
    rows, top, width = ui.get("rows_now") or [], ui["top"], ui.get("rows_width") or 80
    here = stops(ui).get(ui["marked"])
    turn = None if here is None else sum(i <= here for i in begins(rows))

    def inside(rows):
        edges = [0, *begins(rows), len(rows)]
        some = rows if turn is None else rows[edges[turn]:edges[turn + 1]]
        return {row["act"][1] for row in some if (row.get("act") or [""])[0] == "open" and str(row["act"][1])[:7] != "('shut'"}
    keys = inside(rows)
    if keys & ui["open"]:
        ui["open"] = ui["open"] - keys
        now = chat(ui, width)
    else:
        now = rows
        while keys - ui["open"]:  # what opens may hold more that opens
            ui["open"] = ui["open"] | keys
            now = chat(ui, width)
            keys = inside(now) if keys <= ui["open"] else set()
    left = {row["act"] for row in now if row.get("act")}
    order = [*([here] if here is not None else []), *range(top, min(len(rows), top + ui["height"])), *range(min(top, len(rows)) - 1, -1, -1)]
    i = next((i for i in order if rows[i].get("act") in left), None)
    if i is not None and (here is not None or not ui["follow"]):  # this one stays where it is; who is at the end stays there
        ui["pin"] = rows[i]["act"], i, max(0, i - top)


def pointer(ui, kind, x, y, button):
    what, value = point(ui)
    if kind == "wheel":
        if ui["list"]:
            m.menu("wheel", button)
        elif what == "text" and len(m.composer("rows")) > max(1, (ui.get("looks") or [(80, 24)])[0][1] // 3):
            ui["edit"]["top"] = max(0, ui["edit"]["top"] + button)
        else:
            m.scroll("by", 3 * button)
    elif kind == "move":
        ui["drag"] = None
    elif kind == "down" and button == 0:
        ui.update(picked=None, drag=None, down=(what, value))
        if ui["list"] and what not in ("entry", "box", "text"):
            m.menu("back")
        elif what == "text":
            ui["drag"] = "text", value
            m.composer("click", y - value[1], x - value[0])
        elif what == "chat":
            ui["drag"] = "chat", spot(ui, x, y)
    elif kind == "drag" and ui["drag"]:
        what, value = ui["drag"]
        if what == "text":
            m.composer("click", y - value[1], x - value[0], True)
        else:
            _, top, _, h = ui["chat_at"]
            if y < top or y >= top + h:
                m.scroll("by", -2 if y < top else 2)
            if ui["picked"] or spot(ui, x, y) != value:
                ui["picked"] = value, spot(ui, x, y)
    elif kind == "up" and button == 0:
        ui["drag"] = None
        if ui["picked"]:
            text = selection(ui, ui["picked"])
            if text.strip():
                m.copy(text)
        elif (what, value) == ui.get("down"):
            click(ui, what, value, x, y)


def spot(ui, x, y):
    left, top, _, h = ui["chat_at"]
    return max(0, min(y - top, h - 1)) + ui["top"], max(0, x - left)


def click(ui, what, value, x, y):
    if what == "chat":
        file = named(ui, ui.get("rows_now") or [], x, y)
        if file and file[3]:
            return m.piece("link").show(file[0])
        found = under(ui, ui.get("rows_now") or [], x, y)
        if found:
            act_on(ui, found)
    elif what == "entry":
        m.menu("click", value)
    elif what == "answer" and time.monotonic() - ui["ask"]["since"] > 0.7:  # not the second half of a double click
        answer(ui, value)
    elif what == "latest":
        m.scroll("end")


def selection(ui, picked):
    """The text between two places as it was written: without the margin of the screen and the lines at its side."""
    (first, a), (last, b) = sorted(picked)
    picked = []
    for i, row in enumerate(ui["rows_now"][first:last + 1], first):
        cells = [c for span in row["spans"] for one, size in m.draw("split", span[0])
                 for c in ([one] if span[0].strip() not in ("│", "└") else [""]) + [""] * (size - 1)]
        if not edge("".join(cells)):
            picked.append((cells, a if i == first else 0, b if i == last else len(cells)))
    whole = ["".join(cells) for cells, _, _ in picked]
    margin = min((len(line) - len(line.lstrip()) for line in whole if line.strip()), default=0)
    out = []
    for cells, start, end in picked:
        inside, blanks = 0, margin  # the first cell after the margin
        while blanks and inside < len(cells):
            blanks -= len(cells[inside])
            inside += 1
        out.append("".join(cells[max(start, inside):end]).rstrip())
    return "\n".join(out)
