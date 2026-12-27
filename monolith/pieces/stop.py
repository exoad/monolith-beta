"""Stops the running turn."""


def stop(agent=None):
    """Stop the turn: the model's answer, its children, and what `attempt` runs."""
    agent = agent or m.s["agent"]
    if not agent["busy"]:
        return
    agent["stop"] = True
    for child in list(agent["children"]):
        m.stop(child)
    m.touch()
