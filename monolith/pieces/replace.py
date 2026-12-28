"""Changes a passage in a file."""
from pathlib import Path

TOOL = True


def replace(path, old, new):
    """Change one passage of a file: old, which must occur exactly once, becomes new; the rest stays."""
    path = Path(path).expanduser()
    with open(path, newline="") as file:
        before = file.read()
    if "\r\n" in before:  # its line ends stay as they are; read() shows them as plain ones
        old, new = (text.replace("\r\n", "\n").replace("\n", "\r\n") for text in (old, new))
    if not old or before.count(old) != 1:
        raise ValueError(f"the old text occurs {before.count(old) if old else 0} times in {path}, it must be once")
    path.write_text(before.replace(old, new), newline="")
