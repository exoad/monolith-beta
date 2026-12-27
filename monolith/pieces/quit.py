"""Ends the program from the agent's code."""

TOOL = True


def quit():
    """End Monolith as /quit does, once this run is over. The chat is saved."""
    m.s["quit"] = True
