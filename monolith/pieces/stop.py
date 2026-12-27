"""Stops the running turn."""
import time


def stop(agent=None, wait=0):
    """Stop the turn: the model's answer, its children, and what `attempt` runs; with wait, for so many seconds until it is over."""
    agent, until = agent or m.s["agent"], time.monotonic() + wait
    while agent["busy"]:
        agent["stop"] = True
        for child in list(agent["children"]):
            m.stop(child)
        m.touch()
        if time.monotonic() >= until:
            break
        time.sleep(0.01)
