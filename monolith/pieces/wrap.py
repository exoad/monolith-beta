"""Breaks text into lines at words: gives (start, end) for each line."""


def wrap(text, width):
    width, size = max(1, width), m.piece("cells").one
    out, a = [], 0
    for part in text.split("\n"):
        end, plain = a + len(part), part.isascii()
        while True:
            i = min(end, a + width) if plain else fitting(text, a, end, width, size)  # the first that does not fit
            if i >= end:
                break
            if text[i] == " ":
                out.append((a, i))
                a = i + 1
                continue
            cut = text.rfind(" ", a, i) + 1
            for c in "/-,&=":  # also after one of these, in the second half
                at = text.rfind(c, a, i) + 1
                if at > cut and (at - a if plain else sum(map(size, text[a:at]))) > width // 2 and text[at - 2:at - 1] not in ("", " "):  # not after the / of /copy
                    cut = at
            cut = cut if cut > a else i
            out.append((a, cut - 1 if text[cut - 1] == " " else cut))
            a = cut
        out.append((a, end))
        a = end + 1
    return out


def fitting(text, a, end, width, size):
    used = size(text[a]) if a < end else 0
    for i in range(a + 1, end):
        used += size(text[i])
        if used > width:
            return i
    return end


def spans(parts, width):
    """Wraps styled spans: gives one list of spans for each line."""
    text = "".join(p[0] for p in parts)
    lines = []
    for a, b in m.wrap(text, width):
        line, pos = [], 0
        for p in parts:
            s, e = max(a, pos), min(b, pos + len(p[0]))
            if s < e:
                line.append([p[0][s - pos:e - pos], *p[1:]])
            pos += len(p[0])
            if pos >= b:
                break
        lines.append(line)
    return lines
