"""Tells the screen that something changed, and adds items to the list it shows."""
import os, time


def touch(item=None, agent=None):
    """Count a change; with an item, number it and append it to the agent's list."""
    if item is not None:
        with m.s["lock"]:
            m.s["count"] += 1
            item["n"] = m.s["count"]
            (agent or m.s["agent"])["items"].append(item)
    m.s["version"] = time.monotonic_ns()  # no lock: code that is stopped just now would keep it for good
    if "news" in m.s:
        try:
            os.write(m.s["news"][1], b"!")  # the screen may be asleep
        except BlockingIOError:
            pass  # it has not read the last ones yet
    return item
