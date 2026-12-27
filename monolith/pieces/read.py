"""Reads files."""
from pathlib import Path

TOOL = True


def read(path, start=1, count=None):
    """The text of a file, or `count` lines of it from line `start`; a folder gives its names."""
    path = Path(path).expanduser()
    if path.is_dir():
        return sorted(p.name + "/" * p.is_dir() for p in path.iterdir())
    text = path.read_text(errors="replace")
    if start == 1 and count is None:
        return text
    return "".join(text.splitlines(True)[start - 1:None if count is None else start - 1 + count])
