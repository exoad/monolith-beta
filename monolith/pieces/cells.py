"""How many columns a text takes on the screen, or the text cut to a number of columns."""
import unicodedata


def one(c):
    o = ord(c)
    if o < 0x300 or o == 0xFE0F:
        return 1
    if unicodedata.combining(c) or o in (0x200B, 0x200C, 0x200D, 0x2060) or 0xFE00 <= o <= 0xFE0F or 0x1F3FB <= o <= 0x1F3FF:
        return 0
    return 2 if unicodedata.east_asian_width(c) in "WF" else 1


def cells(text, limit=None):
    if limit is None:
        return len(text) if text.isascii() else m.draw("width", text)
    if cells(text) <= limit:
        return text
    if limit <= 0:
        return ""
    used = 0
    for i, c in enumerate(text):
        used += one(c)
        if used > limit - 1:
            return text[:i].rstrip() + "…"
    return text
