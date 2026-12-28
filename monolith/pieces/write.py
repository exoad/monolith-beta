"""Writes files."""
from pathlib import Path

TOOL = True


def write(path, text):
    """Write a whole file: text becomes all of its content. To change a passage, use replace."""
    path = Path(path).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, newline="")
