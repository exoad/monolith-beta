"""Another agent as a function call."""
import threading

TOOL = True


def reply(child):
    """The last words of a child, or what went wrong."""
    said = next((x["content"] for x in reversed(child["messages"]) if x["role"] == "assistant" and x["content"]), "")
    if child.get("failed"):
        said += "\n\nThe child agent failed: " + next(i["text"] for i in reversed(child["items"]) if i["kind"] == "notice")
    return said.strip()


def spawn(task):
    """Give a task to a new agent with its own memory and get its reply; a list of tasks runs in parallel."""
    single, local = isinstance(task, str), m.s["local"]
    parent, item = getattr(local, "agent", None), getattr(local, "item", None)
    tasks = [task] if single else list(task)
    children = [m.new_agent(show=False) for _ in tasks]
    if parent:
        parent["children"] += children
        for child in children:
            child["model"] = parent["model"]
    record = getattr(local, "call", None) or item
    if record is not None:  # the screen shows the work of a child under the call that made it, while it goes on
        record["agents"] = [{"task": text, "items": child["items"]} for text, child in zip(tasks, children)]
    threads = [threading.Thread(target=m.turn, args=pair, daemon=True) for pair in zip(children, tasks)]
    try:
        for thread in threads:
            thread.start()
        while any(thread.is_alive() for thread in threads):
            next((t for t in threads if t.is_alive()), threads[0]).join(0.1)
            busy = [c["items"][-1] for c in children if c["busy"] and c["items"]]
            if busy and item:
                item["latest"] = " ".join(str(busy[-1].get("note") or busy[-1].get("text", "")).split())[-100:]
                m.touch()
    finally:
        for child in children:
            m.stop(child)
            if parent:
                parent["children"].remove(child)
                for kind in ("touched", "named"):
                    parent[kind] = {**child[kind], **parent[kind]}
    replies = [reply(child) for child in children]
    return replies[0] if single else replies
