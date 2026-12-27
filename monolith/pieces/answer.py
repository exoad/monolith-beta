"""Takes the user's answer to a question."""


def answer(said):
    """Answer the question that is waiting: True or False, or a text."""
    if m.s["agent"]["question"]:
        m.s["agent"]["question"]["answer"] = said
    m.touch()
