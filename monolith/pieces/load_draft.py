"""Brings back the unsent text."""


def load_draft():
    """The unsent message of last time, or an empty text."""
    path = m.s["home"] / "draft.txt"
    m.s["draft"] = path.read_text() if path.exists() else ""
    return m.s["draft"]
