"""Changes a passage in a file."""
from pathlib import Path

TOOL = True


def replace(path, old, new):
    """Change one passage of a file: old, which must occur exactly once, becomes new; the rest stays."""
    path = Path(path).expanduser()
    before = path.read_text()
    if not old or before.count(old) != 1:
        raise ValueError(f"the old text occurs {before.count(old) if old else 0} times in {path}, it must be once")
    path.write_text(before.replace(old, new))
