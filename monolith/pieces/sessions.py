"""Lists the saved sessions."""
import json


def sessions(chat=None):
    """Newest first, this chat too: id, title, when, cwd, path of the file with all of it. With an id: what was said and run in that chat."""
    if chat:
        items = m.new_agent(chat, show=False)["items"]
        return "\n\n".join("User: " * (x["kind"] == "user") + (x.get("text") or f"{x['call']}\n-> {x['result']}")
                           for x in items if x["kind"] in ("user", "text") or x["kind"] == "try" and x["call"])  # without one: what runs now
    out = []
    for path in (m.s["home"] / "sessions").glob("*.jsonl"):
        try:
            with open(path) as file:
                head = json.loads(file.readline())
            out.append({"id": path.stem, "title": head["title"], "when": path.stat().st_mtime, "cwd": head["cwd"], "path": str(path)})
        except (ValueError, KeyError, OSError):
            continue
    return m.piece("loader").Rows(sorted(out, key=lambda row: row["when"], reverse=True))
