"""Turns an answer written in markdown into rows."""
import re

INLINE = re.compile(r"(`+)(?P<code>.+?)\1|\*\*(?P<bold>.+?)\*\*|__(?P<bold2>.+?)__|(?<![\w*])\*(?P<it>[^\s*](?:[^*]*[^\s*])?)\*(?![\w*])|(?<!\w)_(?P<it2>[^\s_](?:[^_]*[^\s_])?)_(?!\w)|~~(?P<cut>.+?)~~|\[(?P<name>[^\]]+)\]\((?P<url>[^)\s]+)\)")
ITEM = re.compile(r"^(\s*)([-*+]|\d+[.)])\s+(.*)$")
RULE = re.compile(r"^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$")
NUMBER = re.compile(r"^[~<>≈]?[-+−]?[$€£]?\d[\d,.:' ]*\s*(%|[A-Za-z]{1,3}|°[CF]?)?$")


def inline(text, style="text"):
    out, at = [], 0
    for f in INLINE.finditer(text):
        if f.start() > at:
            out.append([text[at:f.start()], style])
        g = f.groupdict()
        if g["code"]:
            out.append([g["code"].strip() or g["code"], "input"])
        elif g["bold"] or g["bold2"]:
            out += inline(g["bold"] or g["bold2"], "text bold")
        elif g["it"] or g["it2"]:
            out += inline(g["it"] or g["it2"], style + " italic")
        elif g["cut"]:
            out.append([g["cut"], "hint"])
        else:
            out.append([g["name"], "input underline"])
            if g["url"] != g["name"]:
                out.append([" " + g["url"], "input"])
        at = f.end()
    if at < len(text):
        out.append([text[at:], style])
    return out


def split(line):
    line = line.strip()
    line = line[1:] if line.startswith("|") else line
    line = line[:-1] if line.endswith("|") and not line.endswith("\\|") else line
    out, now, code = [], "", False
    for i, c in enumerate(line):
        if c == "`":
            code = not code
        if c == "|" and not code and line[i - 1:i] != "\\":
            out.append(now.strip())
            now = ""
        else:
            now += c
    return [c.replace("\\|", "|") for c in out + [now.strip()]]


def table(lines, width):
    head, marks, body = split(lines[0]), split(lines[1]), [split(x) for x in lines[2:]]
    n = len(head)
    body = [(r + [""] * n)[:n] for r in body]
    grid = [[inline(c, "text bold") for c in head]] + [[inline(c, "number" if NUMBER.match(c) else "text") for c in r] for r in body]
    size = lambda s: sum(m.cells(p[0]) for p in s)
    text = lambda s: "".join(p[0] for p in s)
    want = [max(1, *(size(r[i]) for r in grid)) for i in range(n)]
    least = [min(want[i], max([1] + [m.cells(w) for r in grid for w in text(r[i]).split()])) for i in range(n)]
    room = width - 3 * (n - 1)
    if room < n * 4:
        out = []
        for r in grid[1:]:
            for h, c in zip(grid[0], r):
                out += m.piece("wrap").spans(h + [["  ", "text"]] + c, width)
            out.append([])
        return out[:-1]
    if sum(want) > room:
        if sum(least) > room:
            while sum(least) > room:
                least[least.index(max(least))] -= 1
        have = least[:]
        while sum(have) < room:
            i = max(range(n), key=lambda k: want[k] - have[k])
            if want[i] <= have[i]:
                break
            have[i] += 1
        want = have
    right = []
    for i in range(n):
        mark = marks[i] if i < len(marks) else ""
        full = [text(r[i]) for r in grid[1:] if text(r[i]).strip()]
        right.append(mark.endswith(":") and not mark.startswith(":") or (not mark.startswith(":") and bool(full) and all(NUMBER.match(c) for c in full)))
    out, tall = [], False
    for k, r in enumerate(grid):
        cols = [m.piece("wrap").spans(c, want[i]) for i, c in enumerate(r)]
        high = max(map(len, cols))
        if k > 1 and (high > 1 or tall):
            out.append([])
        tall = high > 1
        for y in range(high):
            line = []
            for i, c in enumerate(cols):
                cell = c[y] if y < len(c) else []
                gap = " " * (want[i] - size(cell))
                line += [[gap, "text"]] + cell if right[i] else cell + [[gap, "text"]]
                if i < n - 1:
                    line.append(["   ", "text"])
            out.append([s for s in line if s[0]])
        if k == 0:
            out.append([["─" * (sum(want) + 3 * (n - 1)), "border"]])
    return out


def markdown(text, width, key=None, margin=()):
    """Rows, each after the spans of `margin`; `key` lets long code fold. While an answer streams in, only its last block is made anew."""
    ui, para, lines = m.s["ui"], [], text.strip("\n").split("\n")
    face = key, width, m.s.get("edits"), frozenset(ui.setdefault("open", set()))
    old, before, i, rows, was = ui.get("written") or (None, [], 0, [], "")
    if old != face or i >= len(lines) - 1 or lines[:i] != before[:i]:
        i, rows, was = 0, [], ""
    lines[i:] = [m.piece("tail").CODES.sub("", line) for line in lines[i:]]
    rows, final = list(rows), None
    fit = m.piece("wrap").spans
    add = lambda s, **k: rows.append({"spans": [*margin, *s] if s else [], "bg": None, "act": None, **k})

    def gap():
        if rows and rows[-1]["spans"]:
            add([])

    def flush():
        if para:
            for s in fit(inline(" ".join(para)), width):
                add(s)
            para.clear()

    while i < len(lines):
        if key is not None and not para and i < len(lines) - 1:  # what stands above a whole line is final
            final = i, len(rows), was
        line = lines[i].replace("\t", "    ")
        bare = line.strip()
        fence = re.match(r"^\s*(```+|~~~+)\s*([\w+-]*)", line)
        item = ITEM.match(line)
        kind = "text"
        if fence:
            flush()
            gap()
            code, i = [], i + 1
            while i < len(lines) and not lines[i].strip().startswith(fence[1]):
                code.append(lines[i].replace("\t", "    "))
                i += 1
            mine = ("code", key, i)
            whole = len(code) <= 12 or mine in ui["open"]
            for c in m.piece("highlight").lines(code if whole else code[:10], fence[2] or "text"):
                for s in fit(c, width - 2):
                    add([["│ ", "border"]] + s)
            if len(code) > 12:
                add([["│ ", "border"], ["show less" if whole else f"{len(code) - 10} more lines", "soft"]], act=("open", mine))
            add([])
        elif not bare:
            flush()
            if not (item is None and was == "item" and i + 1 < len(lines) and ITEM.match(lines[i + 1])):
                gap()
            i += 1
            continue
        elif "|" in line and i + 1 < len(lines) and "-" in lines[i + 1] and "|" in lines[i + 1] and RULE.match(lines[i + 1]):
            flush()
            gap()
            j = i + 2
            while j < len(lines) and "|" in lines[j] and lines[j].strip():
                j += 1
            for s in table(lines[i:j], width):
                add(s)
            add([])
            i = j - 1
        elif re.match(r"^#{1,6}\s", bare):
            flush()
            gap()
            for s in fit(inline(bare.lstrip("#").strip().rstrip("#").strip(), "text bold"), width):
                add(s)
        elif re.match(r"^([-*_])(\s*\1){2,}$", bare):
            flush()
            gap()
            add([["─" * width, "border"]])
            add([])
        elif item:
            flush()
            kind = "item"
            if was == "text" and rows and rows[-1]["spans"]:
                gap()
            deep = min(len(item[1]) // 2, 6) * 2
            mark = "•" if item[2] in "-*+" else item[2]
            body = item[3]
            while i + 1 < len(lines) and lines[i + 1].startswith("  ") and lines[i + 1].strip() and not ITEM.match(lines[i + 1]) and not lines[i + 1].strip().startswith("```"):
                i += 1
                body += " " + lines[i].strip()
            box = re.match(r"^\[([ xX])\]\s+", body)
            if box:
                mark, body = "✓" if box[1] != " " else "○", body[box.end():]
            pad = deep + len(mark) + 1
            for k, s in enumerate(fit(inline(body), max(8, width - pad))):
                add([[" " * deep + mark + " ", "builtin"] if k == 0 else [" " * pad, "text"]] + s)
        elif bare.startswith(">"):
            flush()
            for s in fit(inline(bare.lstrip("> "), "side italic"), width - 2):
                add([["│ ", "border"]] + s)
        else:
            if was == "item":
                gap()
            para.append(bare)
            if line.endswith("  "):
                flush()
        was = kind
        i += 1
    flush()
    if final:
        ui["written"] = face, lines, final[0], rows[:final[1]], final[2]
    while rows and not rows[-1]["spans"]:
        rows.pop()
    return rows
