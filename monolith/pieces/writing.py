"""The tool call that the model is writing, on the screen while it streams in; the real call then takes its place."""
import json
import re
import time


def writing(agent, calls=None, item=None):
    """writing(agent, calls): show what has come. writing(agent, item=real): put the real call there. writing(agent): take away the rest."""
    items = agent["items"]
    if item is not None:
        with m.s["lock"]:
            at = next((i for i, x in enumerate(items) if x.get("writing")), None)
            if at is not None:
                item["n"], items[at] = items[at]["n"], item
        return m.touch(item, agent) if at is None else m.touch() or item
    if calls is None:
        if any(x.get("writing") for x in items[-20:]):
            with m.s["lock"]:
                items[:] = [x for x in items if not x.get("writing")]
            m.touch()
        return None
    now, mine = time.monotonic(), [x for x in items[-20:] if x.get("writing")]
    for number, call in enumerate(calls):
        name, sent = call["function"]["name"], call["function"]["arguments"]
        if number == len(mine):
            mine.append(m.touch({"kind": "try", "writing": True, "running": True, "ok": None, "made": False, "event": "ran", "tool": "python", "version": 0,
                                 "note": "", "code": "", "call": "", "change": None, "result": "", "output": "", "latest": "", "calls": [], "seconds": 0,
                                 "started": now, "read": 0.0, "size": -1}, agent))
        one = mine[number]
        if now - one["read"] < 0.1 or one["size"] == len(sent):
            continue
        one.update(read=now, size=len(sent), code=text(sent, "code"), note=text(sent, "note"))
        if name == "make":
            tool = text(sent, "name")
            one.update(tool=tool, event="made", made=True, call=tool + "(…)")
        elif name and name != "python":
            one.update(tool=name, event="used", made=True, code="", call=partial(name, sent))
        m.touch()
    return None


def text(sent, key):
    """The string that stands for a key in JSON that may not be complete."""
    found = re.search(r'"%s"\s*:\s*"((?:[^"\\]|\\.)*)' % key, sent, re.S)
    if not found:
        return ""
    try:
        said = json.loads('"' + re.sub(r"\\u[0-9a-fA-F]{0,3}$", "", found[1]) + '"', strict=False)
    except ValueError:
        return ""
    return re.sub("[\ud800-\udfff]", "", said)


def partial(name, sent):
    """The call with the arguments that have come so far."""
    for end in ("", "}", '"}', "]}", '"]}'):
        try:
            wanted = json.loads(sent + end)
        except ValueError:
            continue
        if isinstance(wanted, dict):
            wanted.pop("note", None)
            return m.piece("attempt").written(name, list(wanted.values()), {})
    return name + "()"
