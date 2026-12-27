"""Cells: a grid of (character, style, surface), and sending only the cells that changed."""
import itertools
import math
import operator
import os
import re
import unicodedata

SIMPLE = re.compile("[ -~·…─-▟]*")  # one column each
SURE = re.compile("[ -~─-▟]*")  # and that in every terminal
LOOKS = {"bold": "1", "italic": "3", "underline": "4"}


def draw(do, *args):
    """draw("grid", w, h), "put" (grid, x, y, text, style, surface, end) -> next x, "fill", "split" (text), "width", "send"."""
    return {"grid": grid, "put": put, "fill": fill, "split": split, "width": width, "send": send}[do](*args)


PASS, REST, WIDE = 1.6, 0.5, 4.5  # seconds for the light to pass over a word, the pause after it, letters it reaches to each side
FINE = (228, 229, 230, 231)  # from warn to shine with 256 colors


def shimmer(i, now):
    """The style of letter i of a word that a soft light passes over; all such words move in step."""
    at = min(1, now % (PASS + REST) / PASS) * (8 + 2 * WIDE) - WIDE
    far = abs(i - at) / WIDE
    light = (0.5 + 0.5 * math.cos(math.pi * far)) if far < 1 else 0
    return "mix:warn:shine:%d" % round(light * 32) if round(light * 32) else "warn"


def ink(style, table):
    """(rgb, index of 256) of the first word of a style that names a color. mix:a:b:n is n parts of 32 on the way from a to b."""
    for word in style.split():
        if word in table:
            return table[word]
        if word.startswith("mix:"):
            _, a, b, n = word.split(":")
            (one, low), (two, high), n = table[a], table.get(b, table["text"]), int(n)
            index = FINE[min(3, n // 8)] if b == "shine" else round(low + (high - low) * n / 32) if min(low, high) > 231 else high if n > 15 else low
            return tuple(round(x + (y - x) * n / 32) for x, y in zip(one, two)), index
    return table["text"]


def grid(w, h):
    return [[(" ", "text", "base")] * w for _ in range(h)]


def joins(c, code, before):
    """True when this character belongs to the one before it."""
    return (before and before[-1] == "\u200d" or code == 0x200D or 0xFE00 <= code <= 0xFE0F or 0x1F3FB <= code <= 0x1F3FF
            or unicodedata.category(c) in ("Mn", "Me")
            or 0x1F1E6 <= code <= 0x1F1FF and len(before) == 1 and 0x1F1E6 <= ord(before) <= 0x1F1FF)


def split(text):
    """The characters as a person sees them, each with the columns it takes."""
    if SIMPLE.fullmatch(text):
        return [(c, 1) for c in text]
    if "\x1b" in text or "\x9b" in text:
        text = m.piece("tail").CODES.sub("", text)
    out = []
    for c in text:
        code = ord(c)
        if c == "\t":
            out += [(" ", 1)] * 4
        elif code < 32 or 127 <= code < 160:
            continue
        elif out and joins(c, code, out[-1][0]):
            whole, size = out[-1]
            out[-1] = whole + c, 2 if code == 0xFE0F or 0x1F1E6 <= code <= 0x1F1FF else size
        elif unicodedata.category(c) != "Cf":
            out.append((c, 2 if unicodedata.east_asian_width(c) in "WF" else 1))
    return out


def width(text):
    return sum(size for _, size in split(text))


def put(g, x, y, text, style="text", surface=None, end=None):
    if not 0 <= y < len(g):
        return x
    row = g[y]
    end = len(row) if end is None else min(end, len(row))
    if SIMPLE.fullmatch(text) and 0 <= x <= end and not style.startswith("shimmer "):
        text = text[:end - x]
        row[x:x + len(text)] = [(c, style, surface or old[2]) for c, old in zip(text, row[x:])]
        return x + len(text)
    if style.startswith("shimmer ") and colors():
        for i, (c, size) in enumerate(split(text)):  # frame gives each letter its light
            x = put(g, x, y, c, "shimmer:%d warn" % i, surface, end)
        return x
    for c, size in split(text):
        if x + size > end:
            break
        if x >= 0:
            row[x] = c, style, surface or row[x][2]
            if size == 2:
                row[x + 1] = "", style, surface or row[x + 1][2]
        x += size
    return x


def fill(g, x, y, w, h, surface):
    for row in g[max(0, y):max(0, y + h)]:
        for i in range(max(0, x), min(len(row), x + w)):
            row[i] = " ", "text", surface


def colors():
    env = os.environ
    if env.get("NO_COLOR"):
        return 0
    return 24 if env.get("COLORTERM") in ("truecolor", "24bit") or "kitty" in env.get("TERM", "") or m.s["ui"].get("deep") else 8


def pen(style, surface, table, depth):
    words = style.split()
    color = ink(style, table)
    code = ["0"] + [LOOKS[word] for word in words if word in LOOKS]
    ground = ink(surface if surface in table or surface.startswith("mix:") else "base", table)
    if depth == 24:
        code += ["38;2;%d;%d;%d" % color[0], "48;2;%d;%d;%d" % ground[0]]
    elif depth == 8:
        code += ["38;5;%d" % color[1], "48;5;%d" % ground[1]]
    elif surface == "band":
        code.append("7")
    return "\x1b[" + ";".join(code) + "m"


def placed(cells, x):
    """Terminals disagree on the width of some characters: after each of these, say where the next one goes."""
    out = []
    for i, c in enumerate(cells):
        wide = cells[i + 1:i + 2] == [""]
        out.append(c if not c or SURE.fullmatch(c) else "%s\x1b[%dG" % (c, x + i + 2 + wide))
    return "".join(out)


def send(g, caret, everything=False):
    """Sends what changed: in each row only from the first to the last cell that is different."""
    ui, table, depth, pens = m.s["ui"], m.theme(), colors(), {}
    face = table, depth, pen  # new colors or a new way to draw them: a cell says only the name of its color
    before, out = ui.get("sent") or [], []
    whole = everything or len(before) != len(g) or ui.get("look") != face
    for y, row in enumerate(g):
        a, b = 0, len(row) - 1
        if not whole and len(before[y]) == len(row):
            old = before[y]
            if old is row or old == row:
                continue
            while old[a] == row[a]:
                a += 1
            while old[b] == row[b]:
                b -= 1
            while a and "" in (old[a][0], row[a][0]):  # never half of a wide character
                a -= 1
            while b + 1 < len(row) and "" in (old[b + 1][0], row[b + 1][0]):
                b += 1
        out.append("\x1b[%d;%dH" % (y + 1, a + 1))
        for look, cells in itertools.groupby(row[a:b + 1], operator.itemgetter(1, 2)):
            if look not in pens:
                pens[look] = pen(*look, table, depth)
            some = [cell[0] for cell in cells]
            text = "".join(some)
            out += pens[look], text if SURE.fullmatch(text) else placed(some, a)
            a += len(some)
    spot = "\x1b[%d;%dH\x1b[?25h" % (caret[1] + 1, caret[0] + 1) if caret else "\x1b[?25l"
    if depth and ui.get("look") != face:
        out.append("\x1b]12;#%02x%02x%02x\x1b\\" % table["add"][0])  # the caret
    if out or spot != ui.get("spot"):
        m.term("write", "\x1b[?2026h" + ("\x1b[?25l" if out else "") + "".join(out) + "\x1b[0m" + spot + "\x1b[?2026l")
    ui["sent"], ui["spot"], ui["look"] = g, spot, face
