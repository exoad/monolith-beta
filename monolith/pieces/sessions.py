"""Lists the saved sessions."""
import json


def sessions():
    """Newest first: id, title, when, cwd."""
    out = []
    for path in (m.s["home"] / "sessions").glob("*.jsonl"):
        try:
            with open(path) as file:
                head = json.loads(file.readline())
            out.append({"id": path.stem, "title": head["title"], "when": path.stat().st_mtime, "cwd": head["cwd"]})
        except (ValueError, KeyError, OSError):
            continue
    return sorted(out, key=lambda row: row["when"], reverse=True)
