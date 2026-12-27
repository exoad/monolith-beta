"""Tells the screen that something changed, and adds items to the list it shows."""


def touch(item=None, agent=None):
    """Count a change; with an item, number it and append it to the agent's list."""
    with m.s["lock"]:
        if item is not None:
            m.s["count"] += 1
            item["n"] = m.s["count"]
            (agent or m.s["agent"])["items"].append(item)
        m.s["version"] += 1
    return item
