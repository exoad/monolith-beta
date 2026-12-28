"""Tells the screen that something changed, and adds items to the list it shows."""
import time


def touch(item=None, agent=None):
    """Count a change; with an item, number it and append it to the agent's list."""
    if item is not None:
        with m.s["lock"]:
            m.s["count"] += 1
            item["n"] = m.s["count"]
            (agent or m.s["agent"])["items"].append(item)
    m.s["version"] = time.perf_counter_ns()  # the other clock of Windows goes in steps of 16 ms; no lock: code that is stopped just now would keep it for good
    if "news" in m.s:
        m.term("news")  # the screen may be asleep
    return item
