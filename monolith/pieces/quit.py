"""Ends the program from the agent's code."""

TOOL = True


def quit() -> None:
    """Close Monolith. The chat is saved."""
    m.s["quit"] = True
