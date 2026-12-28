"""Makes a text short for the screen: paths relative to the agent's folder, ~ for the home folder, and numbers without their noise."""
import os
import re

LONG = re.compile(r"(?<![\w:/~.])(?:~|\.{1,2})?/?[^\s\"'`:,()\[\]{}/]*(?:/[^\s\"'`:,()\[\]{}/]+){2,}")


def forms(path):
    """The ways a folder may be written, the longest first."""
    real = os.path.realpath(path)
    both = {path.rstrip("/"), real.rstrip("/")}
    both |= {p[8:] for p in both if p.startswith("/private/")}
    return sorted((p for p in both if p.count("/") > 1), key=len, reverse=True)


def middle(found):
    """A long path without its middle; the name of the file always stays."""
    path = found[0]
    if len(path) <= 48:
        return path
    parts = path.split("/")
    first = "/".join(parts[:2]) if parts[0] in ("", "~", ".", "..") else parts[0]
    return first + "/…/" + parts[-1]


def short(text, cut=False):
    """With cut, long paths lose their middle too."""
    text = str(text or "")
    if m.s.get("windows"):  # with one stroke, with two as Python writes it, with the other one, or mixed
        for folder, name in (((m.s.get("agent") or {}).get("cwd") or os.getcwd(), ""), (os.path.expanduser("~"), "~")):
            here = r"(?:\\{1,2}|/)".join(map(re.escape, folder.split("\\")))
            text = re.sub(here + r"(\\{1,2}|/)(?=[^\s\"'])", lambda found: name + found[1] if name else "", text, flags=re.I)
            text = re.sub(here + r"(?![\w.\\/-])", lambda _: name or ".", text, flags=re.I)
    if "/" not in text:
        return text
    cwd = (m.s.get("agent") or {}).get("cwd") or os.getcwd()
    for folder, name in [(f, "") for f in forms(cwd)] + [(f, "~") for f in forms(os.path.expanduser("~"))]:
        if folder in text:
            here = r"(?<![\w.~/-])" + re.escape(folder)
            text = re.sub(here + r"/(?=[^\s\"'])", lambda _: name + "/" if name else "", text)
            text = re.sub(here + r"(?![\w.-])", lambda _: name or ".", text)
    return LONG.sub(middle, text) if cut else text


def fitted(path, room):
    """A path in so many columns: its folders are cut before the name of the file is."""
    folder, name = os.path.split(path)
    if m.cells(path) <= room or not folder:
        return m.piece("entry").middle(path, room)
    left = room - m.cells(name) - 1
    return m.cells(folder, left) + "/" + name if left > 1 else m.piece("entry").middle(name, room)


def cut(text, room):
    """A text in so many columns; of a path the end stays."""
    path = text.startswith(("/", "~/", "./", "../")) or "/" in text and not re.search(r"\s|://", text)
    return fitted(text, room) if path else m.cells(text, room)


def round_off(text):
    """-8550.219999999998 is drawn as -8550.22 and 0.3333333333333333 as 0.3333; the model has seen all of it."""
    def one(found):
        value = float(found[0])
        near = f"{value:.12g}"
        return near if len(near.partition(".")[2]) <= 6 and "e" not in near else f"{value:.4f}" if abs(value) >= 1 else f"{value:.4g}"
    return re.sub(r"(?<![\w.])-?\d+\.\d{10,}(?![\w.])", one, str(text or ""))
