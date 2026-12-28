"""Gives work to an agent and waits for its reply. A message of the user is this call too, at the first level."""
import time

TOOL = True


def reply(child, since):
    """The last words of an agent since then, or what went wrong."""
    said = next((x["text"] for x in reversed(child["items"]) if x["kind"] == "text" and x["n"] > since), "")
    if child.get("failed"):
        said += "\n\nThe agent failed: " + next(i["text"] for i in reversed(child["items"]) if i["kind"] == "notice")
    return said.strip()


def agent(task, new=False):
    """Ask your agent and get its reply; a list asks new agents at once."""
    local, since, single = m.s["local"], m.s["count"], isinstance(task, str)
    parent, item, tasks = getattr(local, "agent", None), getattr(local, "item", None), [task] if single else list(task)
    if parent and parent is m.s.get("user") and single and not new:
        children = [m.s["agent"]]  # the user's agent is the chat: it goes on, and its work stands there
    else:
        deep = (parent or {}).get("deep", 0) + 1
        if deep > 5:  # such as a tool that starts agents, which see that tool and call it
            raise m.piece("model").fail("Five agents stand above this one already. Do the task here, without another agent.")
        children = [{**m.new_agent(show=False), "deep": deep} for _ in tasks]
        for child in children if parent else ():
            child["model"] = (m.s["agent"] if parent is m.s.get("user") else parent)["model"]
            parent["children"].append(child)
        if item:  # the screen shows the work of a child under the call that made it, while it goes on
            (local.call or item)["agents"] = [{"task": text, "items": child["items"]} for text, child in zip(tasks, children)]
    try:
        for child, text in zip(children, tasks):
            m.send(text, child)
        while any(child["busy"] for child in children):
            time.sleep(0.05)
            busy = [c["items"][-1] for c in children if c["busy"] and c["items"]]
            if busy and item and busy[-1] is not item:
                item["latest"] = " ".join(str(busy[-1].get("note") or busy[-1].get("text", "")).split())[-100:]
                m.touch()
    except BaseException:  # whoever waits and is stopped stops them too
        for child in children:
            m.stop(child)
        raise
    finally:
        for child in children if parent else ():
            if child in parent["children"]:
                parent["children"].remove(child)
                for kind in ("touched", "named"):
                    parent[kind] = {**child[kind], **parent[kind]}
    replies = [reply(child, since) for child in children]
    return replies[0] if single else replies
