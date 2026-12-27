"""Writes a session to its file, and reads it back."""
import json, os, time


def session(agent=None):
    """Append what is new to sessions/ID.jsonl."""
    agent = agent or m.s["agent"]
    path = m.s["home"] / "sessions" / (agent["id"] + ".jsonl")
    items, messages, rows = agent["items"], agent["messages"], []
    before, size = (agent["saved"][:], agent.get("rewritten", False), agent.get("late", [])), path.stat().st_size if path.exists() else 0
    first = [*agent["asks"][:1], *("/" + x["code"] for x in items if x.get("own"))]
    if not first:
        return path
    if not size:
        rows.append({"id": agent["id"], "cwd": agent["cwd"], "when": time.time(), "title": first[0][:200]})
        agent["saved"] = [0, 0]
    late = agent.get("late", [])  # calls of the user that still ran when what follows them was written
    rows += [{"item": item} for item in late if not item["running"]]
    agent["late"] = [item for item in late if item["running"]]
    while agent["saved"][0] < len(items):
        item = items[agent["saved"][0]]
        if item.get("running") is True and item.get("own"):
            agent["late"].append(item)
        elif item.get("running") is True or item.get("done") is False:
            break
        else:
            rows.append({"item": item})
        agent["saved"][0] += 1
    if agent.pop("rewritten", False):
        rows.append({"messages": messages})
    else:
        rows += [{"message": message} for message in messages[agent["saved"][1]:]]
    agent["saved"][1] = len(messages)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "ab+") as file:
            os.chmod(path, 0o600)  # nobody else on this computer reads it
            file.seek(max(0, size - 1))
            torn = file.read(1) not in (b"", b"\n")  # the program was killed
            file.write(b"\n" * torn + "".join(json.dumps(row, default=str) + "\n" for row in rows).encode())
        agent["unsaved"] = False
        m.piece("term").note(agent["id"])
    except OSError as error:  # the work goes on, and the next time all of it is written
        agent["saved"], agent["rewritten"], agent["late"] = before
        if path.exists() and path.stat().st_size > size:
            os.truncate(path, size)
        agent["failed"] = True
        if not agent.get("unsaved"):
            agent["unsaved"] = True
            m.touch({"kind": "notice", "text": f"This chat could not be saved: {error}", "error": True}, agent)
    return path


def crashed(agent):
    """A run without a result has ended the whole program. It gets one, for the screen and for the model."""
    messages, says = agent["messages"], ("Monolith itself ended while this ran: code that can crash, such as ctypes, belongs "
                                         "into a program of its own, sh(\"python3 file.py\").")
    at = next((i for i in range(len(messages) - 1, -1, -1) if messages[i]["role"] != "tool"), 0)
    calls = (messages[at].get("tool_calls") or [])[len(messages) - at - 1:] if messages else []
    for call in calls:
        first, (wanted, _) = call is calls[0], m.mend(dict(call["function"]))
        messages.append({"role": "tool", "tool_call_id": call["id"], "content": says if first else "Not run."})
        if first:
            m.touch({**m.piece("attempt").blank(agent), **m.piece("attempt").told(call["function"]["name"], wanted),
                     "running": False, "result": "crashed", "output": says}, agent)


def load(agent, name):
    """Fill an agent from a saved session; name is an id, or True for the newest."""
    if name is True:
        found = m.sessions()
        if not found:
            return
        name = found[0]["id"]
    path = m.s["home"] / "sessions" / (name + ".jsonl")
    if not path.exists():
        raise m.piece("model").fail(f"There is no session {name}.")
    for line in path.read_text().splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if "item" in row:
            m.touch(row["item"], agent)
            if row["item"]["kind"] == "user":
                agent["heard"] = {x["n"] for x in agent["items"]}  # what the user ran before it was told then
                agent["asks"].append(row["item"].get("sent") or row["item"]["text"])
        elif "messages" in row:
            agent["messages"][:] = row["messages"]
        elif "message" in row:
            agent["messages"].append(row["message"])
    agent["id"], agent["saved"] = name, [len(agent["items"]), len(agent["messages"])]
    crashed(agent)
    agent["notes"].append("This session was closed and opened again. The variables in python are gone; "
                          "files and tools are still there.")
