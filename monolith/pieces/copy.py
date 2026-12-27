"""Copies text and says so on the edge of the text box."""
import time


def copy(text):
    m.clipboard(text)
    m.s["ui"]["say"] = "Copied.", time.monotonic() + 1.5
