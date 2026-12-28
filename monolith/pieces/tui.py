"""The screen: opens the terminal, draws pass after pass, and always gives the terminal back."""
import signal
import threading
import time


def tui():
    """Run until m.s["quit"], then say how to continue this chat."""
    ui = m.s.setdefault("ui", {})

    def again(*_):
        ui["looks"] = None
        m.touch()
    for name in ("SIGCONT", "SIGWINCH") if not m.s["windows"] else ():
        signal.signal(getattr(signal, name), again)  # also when the size is soon the same again: the terminal has moved its rows
    try:
        m.term("open")
        draft = m.load_draft()
        if draft:
            m.composer("set", draft)
            ui["edit"]["old"] = True
            ui["say"] = "Your unsent text from last time. <End> goes on with it, <C-c> clears it.", time.monotonic() + 30
        run(ui)
    finally:
        m.s["quit"] = True  # from here on another ctrl+c changes nothing
        try:
            m.save_draft(unsent())
        finally:
            m.term("close")
    if m.s.get("changed"):
        m.term("write", "If Mono looks wrong since a change:  mono --safe\n")
    if m.s["agent"]["items"]:
        m.term("write", "To continue this chat:  mono --resume %s\n" % m.piece("tail").clean(m.s["agent"]["id"]))


def run(ui):
    """Pass after pass. A pass that hangs is broken off after five seconds, so that a changed piece in it is taken back."""
    def late(*_):
        raise TimeoutError("no end after 5 seconds")
    clock = getattr(signal, "setitimer", lambda *_: None)  # Windows has none: there only `mono --safe` helps
    if not m.s["windows"]:
        signal.signal(signal.SIGALRM, late)
    failed = pause = 0
    while not m.s.get("quit"):
        try:
            m.term("wait", pause)
            clock(0, 5, 5)
            pause = m.frame() or 0
            failed = 0
        except Exception as error:  # a broken pass must not end the program
            failed += 1
            if failed > 20:
                raise
            ui["say"] = "The screen had an error: %s: %s" % (type(error).__name__, error), time.monotonic() + 5
            pause = 0.05
        finally:
            clock(0, 0)


def unsent():
    """What was written but never read by the model: the messages still waiting, and the text in the box."""
    with m.s["lock"]:
        waiting = list(m.s["agent"]["queue"])
        m.s["agent"]["queue"].clear()
    text = m.composer("unsent")
    return "\n\n".join(waiting + [text] * bool(text.strip())) if waiting else text
