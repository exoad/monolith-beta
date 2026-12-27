"""The empty chat: only the name, until there is something to read or to write. `"splash": false` in config.json leaves the page empty."""
import time

NAME = "monolith"
MOVE, PASS, REST = 0.4, 3.2, 5.8  # seconds: for the name to come or go, for the light to cross it, and between two lights


def splash(g=None, x=0, y=0, w=0, h=0):
    """splash() shows the name over any chat until the next key or click. With a grid it draws: every pass of the screen does that."""
    ui, agent, now, color = m.s["ui"], m.s["agent"], time.monotonic(), m.piece("draw").colors()
    items, s = len(agent["items"]), ui["splash"]
    if g is None:
        return ui.update(called=items, dirty=True)
    empty = not (items or agent["busy"] or ui["edit"]["text"] or ui["list"])
    to = int(empty or items > 0 and ui["called"] == items and not agent.get("question"))  # something new to read is never hidden
    if s and s["over"] != bool(items):  # the first message, or another chat: it is there at once
        s = ui["splash"] = None
    if not s and (not to or empty and ui["called"] != items and not m.config().get("splash", True)):
        return
    s = ui["splash"] = s or {"come": 0, "to": 0, "at": now, "since": now, "over": bool(items)}
    if s["to"] != to:  # turning back begins where it is
        s.update(come=place(s, now, color), to=to, at=now)
    k = place(s, now, color)
    if not k and not to:
        ui["splash"] = None
        return
    ui["dirty"] = ui["dirty"] or k != to
    gone = (now - s["since"]) % (PASS + REST)
    s["next"] = now + (0.08 if color and gone < PASS else PASS + REST - gone)  # between two lights nothing moves
    if items:
        if to:
            ui["zones"].clear()  # nobody clicks on what cannot be seen
        g[y:y + h] = map(list, g[y:y + h])  # the painted rows of the chat stay whole
        n = int(8 * max(0, 1 - 1.7 * k)) * 4  # in eight steps, so that a full chat stays cheap
        if n < 32:
            veil(g[y:y + h], n)
        k = max(0, 1.7 * k - 0.7)
    name, gap = round(8 * k) * 4, " " * (w > 2 * len(NAME) + 4)
    at, row = x + (w - len(gap.join(NAME))) // 2, y + min(h - 2, len(g) // 3 - 2)  # it stays there when a question makes the page smaller
    light = gone / PASS * (len(NAME) + 8) - 4 if color else -9
    for i, c in enumerate(NAME if name and h > 2 else ""):
        near = max(0, 1 - abs(i - light) / 4)
        n = round(4 * near * near * (3 - 2 * near)) * 8
        at = m.draw("put", g, at, row, c + gap, ("mix:soft:text:%d" % n if n and name == 32 else fade("text" if n > 16 else "soft", name)) + " bold")


def place(s, now, color):
    """Where it is on the way: 0 is the chat, 1 the name."""
    part = min(1, (now - s["at"]) / MOVE) if color else 1
    return s["come"] + (s["to"] - s["come"]) * part * part * (3 - 2 * part)


def fade(word, n):
    """A color that is n parts of 32 above the page."""
    return "mix:base:%s:%d" % (word.split(":")[2] if word.startswith("mix:") else word, n) if n < 32 else word


def veil(rows, n):
    """Fade the chat that is on the grid."""
    blank = " ", "text", "base"
    for row in rows:
        used = [i for i, cell in enumerate(row) if cell != blank]
        for i in range(used[0], used[-1] + 1) if used else ():  # with the spaces between words: one color for a whole line
            c, style, ground = row[i]
            style = style.partition(" ")[2] if style.startswith("shimmer:") else style  # no light on a word that fades
            word, _, looks = style.partition(" ")
            row[i] = (c, fade(word, n) + " " * bool(looks) + looks, fade(ground, n) if ground != "base" else ground) if n else blank
