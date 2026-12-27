"""Breaks text into lines at words: gives (start, end) for each line."""


def wrap(text, width):
    width = max(1, width)
    size = m.piece("cells").one
    out, start = [], 0
    for part in text.split("\n"):
        end = start + len(part)
        if part.isascii() and len(part) <= width:
            out.append((start, end))
            start = end + 1
            continue
        a, i, used, gap = start, start, 0, -1
        while i < end:
            c = text[i]
            w = size(c)
            if used + w > width and i > a:
                if c == " ":
                    out.append((a, i))
                    a = i + 1
                elif gap > a:
                    cut = gap
                    out.append((a, cut - 1 if text[cut - 1] == " " else cut))
                    a = cut
                else:
                    out.append((a, i))
                    a = i
                used, gap, i = 0, -1, a
                continue
            used += w
            i += 1
            if c == " " or (c in "/-,&=" and used > width // 2 and text[i - 2:i - 1] not in ("", " ")):  # not after the / of /copy
                gap = i
        out.append((a, end))
        start = end + 1
    return out


def spans(parts, width):
    """Wraps styled spans: gives one list of spans for each line."""
    text = "".join(p[0] for p in parts)
    lines, at, k = [], 0, 0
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
