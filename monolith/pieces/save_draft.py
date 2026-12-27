"""Keeps the unsent text."""


def save_draft(text):
    """Write the unsent message to the store."""
    path = m.s["home"] / "draft.txt"
    if not text.strip() and path.exists() and path.read_text() != m.s.get("draft", ""):
        return  # an empty box does not take away what another window wrote
    m.s["draft"] = text
    m._write(path, text)
