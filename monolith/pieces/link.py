"""The file whose name stands under the mouse, and opening it with the system."""
import os
import re
import shutil
import subprocess
import sys
import time

WORD = re.compile(r"""(?:[A-Za-z]:(?=[\\/]))?[^\s"'`(),:;=<>\[\]{}|│└]*[^\s"'`(),:;=<>\[\]{}|│└.!?]""")
SAFE = set("html htm pdf txt md csv tsv json log rtf svg png jpg jpeg gif webp heic bmp tiff mp3 m4a wav flac ogg opus aac mp4 m4v mov mkv webm avi docx xlsx pptx odt ods odp epub".split())  # never runs as a program


def find(name):
    """The full path: from the agent's folder on, or of a file that this chat has changed or named, the latest first."""
    (head, cut, tail), items, cwd = name.partition("…"), m.s["agent"]["items"], m.s["agent"].get("cwd") or os.getcwd()
    if not re.search(r"[./]", name) or cut and not tail:
        return None
    name, tail, plain = name.replace(os.sep, "/"), tail.replace(os.sep, "/"), lambda p: p.replace(os.sep, "/")
    said = [f["path"] for it in reversed(items) for f in it.get("files") or ()]
    said += [x for it in reversed(items) for c in (it, *(it.get("calls") or ())) for x in ((c.get("diff") or {}).get("path"), c.get("result"), c.get("output"))]
    last = (tail or name).rpartition("/")[2]
    full = lambda path: os.path.normpath(os.path.join(cwd, os.path.expanduser(path.strip())))
    fits = lambda p: plain(p).endswith(tail) and m.short(p).startswith(head) if cut else plain(p).endswith("/" + name)
    return next((p for p in (full(name), *filter(fits, (full(p) for p in said if isinstance(p, str) and p.rstrip().endswith(last)))) if os.path.isfile(p)), None)


def link(row, column):
    """(full path, its first column, its end, whether a click opens it) for the name of a file that is there, else None."""
    ui, now, act = m.s["ui"], (column, len(m.s["agent"]["items"])), row.get("act")
    if (ui.get("named") or [None])[0] is row and ui["named"][1] == now:  # looked up once, not on every drawing
        return ui["named"][2]
    ui["named"], places, text = (row, now, None), [], ""
    for span in row["spans"]:  # a name with spaces is a span of its own
        places.append((len(text), len(text := text + "".join(c for c, _ in m.draw("split", span[0])))))
    for a, b in places + [w.span() for w in WORD.finditer(text)]:
        name = text[a:b].strip(" \"'`")
        a = text.find(name, a)
        first, end = m.cells(text[:a]), m.cells(text[:a + len(name)])
        if first <= column < end and (path := find(name)):
            ui["named"] = row, now, (path, first, end, not act or act[0] == "open" and act[1][0] == "file" and not row.get("bg"))
            break
    return ui["named"][2]


def show(path):
    """Opens a file. Of what could run as a program only the folder; from another computer the path is copied."""
    mac, windows, env = sys.platform == "darwin", m.s["windows"], os.environ
    path, opener = os.path.realpath(path), windows or shutil.which("open" if mac else "xdg-open")
    safe = path.rpartition(".")[2].lower() in SAFE and (windows or not os.access(path, os.X_OK))
    here = opener and not (env.get("SSH_CONNECTION") or env.get("SSH_TTY")) and (mac or windows or env.get("DISPLAY") or env.get("WAYLAND_DISPLAY"))
    say = ("Opening " if safe else "Opening the folder of ") + os.path.basename(path) if here else "It cannot be opened from here. Its path "
    last = (m.s["ui"].get("say") or [""])[0]
    if last == say or not here and last.startswith(say):
        return  # the second half of a double click
    if not here:
        m.s["ui"]["say"] = say + ("was sent to the terminal." if m.clipboard(path) else "is copied."), time.monotonic() + 4
        return
    m.s["ui"]["say"] = say, time.monotonic() + 2
    if windows:
        return os.startfile(path if safe else os.path.dirname(path))
    what = [path] if safe else ["-R", path] if mac else [os.path.dirname(path)]
    subprocess.run(["/bin/sh", "-c", '"$@" >/dev/null 2>&1 &', "sh", opener, *what], stdin=subprocess.DEVNULL, start_new_session=True)  # not a child: /stop leaves it alone
