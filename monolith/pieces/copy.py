"""Copies text and says so on the edge of the text box."""
import time


def copy(text=None) -> None:
    """Copy the last answer, or this text."""
    text = text or next((x["text"].strip() for x in reversed(m.s["agent"]["items"]) if x["kind"] == "text"), None)
    if text is None:
        raise m.piece("model").fail("There is no answer to copy yet.")
    said = m.clipboard(str(text))
    m.s["ui"]["say"] = said or "Copied.", time.monotonic() + (6 if said else 1.5)
