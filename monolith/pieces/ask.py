"""Asks the user, and waits for the answer."""
import time

TOOL = True


def wait(question, known=lambda: None):
    """Show a question and wait for the answer, without a lock, one at a time; None if there is none. known() is asked
    when its turn comes: an answer that was given while it waited."""
    agent, shown = getattr(m.s["local"], "agent", None) or m.s["agent"], m.s["agent"]
    if known() is not None or not m.s["screen"]:
        return known()
    begun, item = time.monotonic(), getattr(m.s["local"], "item", None)
    question["by"] = item and item.get("n")  # the run that waits, for the screen
    over = lambda: agent["stop"] or m.s["quit"] or shown is not m.s["agent"]
    while m.s.setdefault("asking", question) is not question and not over():
        time.sleep(0.05)
    try:
        if known() is None and not over():
            shown["question"] = question
            m.touch()
            while "answer" not in question and not over():
                time.sleep(0.05)
            if question["kind"] and "answer" in question:
                shown["allowed"][question["kind"]] = question["answer"]
        return known() if known() is not None else question.get("answer")
    finally:
        if m.s.get("asking") is question:
            shown["question"] = None
            del m.s["asking"]
        if item:
            item["started"] += time.monotonic() - begun
        m.touch()


def ask(question, choices=None, default=None):
    """Ask the user something, with up to four short choices or as an open question; returns the choice or the words
    typed instead, or default when nobody answers."""
    said = wait({"text": str(question), "kind": "", "choices": list(dict.fromkeys(map(str, choices or [])))[:4]})
    return default if said is None else said
