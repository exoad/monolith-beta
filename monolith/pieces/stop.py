"""Stops the running turn."""
import os, signal


def stop(agent=None):
    """Stop the turn: the model's answer, running code, its commands and its children."""
    agent = agent or m.s["agent"]
    if not agent["busy"]:
        return
    agent["stop"] = True
    for child in list(agent["children"]):
        m.stop(child)
    for process in list(agent["procs"]):
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except OSError:
            pass
    m.touch()
