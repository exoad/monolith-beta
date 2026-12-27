"""The name of agent() for new agents only."""

TOOL = True


def spawn(task):
    """Give a task to a new agent with its own memory and get its reply; a list of tasks runs in parallel."""
    return m.agent(task, new=True)
