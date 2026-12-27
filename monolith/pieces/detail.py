"""What is opened: code, output or the change of a file, as lines."""
import difflib
import re


def pairs(change):
    """Finds the words that differ between a removed line and the line that replaced it."""
    marks, i = {}, 0
    word = re.compile(r"\w+|\s+|.")
    while i < len(change):
        a = i
        while i < len(change) and change[i][1] == "-":
            i += 1
        b = i
        while i < len(change) and change[i][1] == "+":
            i += 1
        for x, y in zip(range(a, b), range(b, i)):
            old, new = word.findall(change[x][2]), word.findall(change[y][2])
            s = difflib.SequenceMatcher(None, old, new, False)
            if s.ratio() > 0.4:
                ops = []
                for kind, *o in s.get_opcodes():
                    if kind == "equal":
                        continue
                    if ops and not "".join(old[ops[-1][1]:o[0]]).strip():  # only a space between two changes: one change
                        ops[-1] = [ops[-1][0], o[1], ops[-1][2], o[3]]
                    else:
                        ops.append(o)
                size = lambda words, n: len("".join(words[:n]))
                marks[x] = [(size(old, o[0]), size(old, o[1])) for o in ops]
                marks[y] = [(size(new, o[2]), size(new, o[3])) for o in ops]
        i = max(i, a + 1)
    return marks


def diff(change, width):
    change = change.get("rows") if isinstance(change, dict) else change  # a call keeps the counts with the rows
    change = [[a, b, str(c).replace("\t", "    ").rstrip("\n")] for a, b, c in change or []]
    marks, out = pairs(change), []
    for k, (_, sign, text) in enumerate(change):
        if sign == " ":
            parts = m.highlight(text, "python", "soft")
        else:
            tone, deep = ("add", "add_bg") if sign == "+" else ("error", "remove_bg")
            parts, at = [], 0
            for a, b in marks.get(k, []):
                parts += [[text[at:a], "soft"], [text[a:b], tone + " bold", deep]]
                at = b
            parts.append([text[at:], "soft" if k in marks else tone])
        for j, s in enumerate(m.piece("wrap").spans([p for p in parts if p[0]], width - 2)):
            out.append([[(sign if j == 0 else " ") + " ", "add" if sign == "+" else "error" if sign == "-" else "hint"]] + s)
    return out


def code(text, width):
    lines = m.short(text).strip("\n").replace("\t", "    ").split("\n")
    return [s for line in m.piece("highlight").lines(lines) for s in m.piece("wrap").spans(line, width)]


def output(text, width, tone="text"):
    text = m.piece("tail").CODES.sub("", m.short(text)).expandtabs(4)
    lines = [x.rsplit("\r", 1)[-1] for x in text.replace("\r\n", "\n").strip("\n").split("\n")]
    if len(lines) > 2000:
        lines = lines[:1000] + [f"({len(lines) - 2000} lines left out here)"] + lines[-1000:]
    return [s for x in lines for s in m.piece("wrap").spans(m.highlight(x, "output", tone), width)] if text.strip() else []


def detail(kind, value, width):
    """detail("code" | "output" | "diff", what, width) -> lists of spans, one for each line."""
    return {"code": code, "output": output, "diff": diff}[kind](value, width)
