"""The screen: opens the terminal, draws pass after pass, and always gives the terminal back."""
import atexit
import signal
import threading
import time


def tui():
    """Run until m.s["quit"], then say how to continue this chat."""
    ui = m.s.setdefault("ui", {})
    ui.setdefault("open", set())

    def again(*_):
        ui["looks"] = None
    if threading.current_thread() is threading.main_thread():
        signal.signal(signal.SIGCONT, again)
        signal.signal(signal.SIGWINCH, again)  # also when the size is soon the same again: the terminal has moved its rows
    atexit.register(close)
    try:
        m.term("open")
        draft = m.load_draft()
        if draft:
            m.composer("set", draft)
            ui["say"] = "Your unsent text from last time. <C-c> clears it.", time.monotonic() + 30
        if "yes" not in m.config():
            threading.Thread(target=lambda: m.piece("ask").first(), daemon=True).start()
        run(ui)
    finally:
        m.s["quit"] = True  # from here on another ctrl+c changes nothing
        try:
            m.save_draft(unsent())
        finally:
            close()
            atexit.unregister(close)
    if m.s["agent"]["items"]:
        m.term("write", "To continue this chat:  mono --resume %s\n" % m.piece("tail").clean(m.s["agent"]["id"]))


def run(ui):
    """Pass after pass. A pass that hangs is broken off after five seconds, so that a changed piece in it is taken back.
    That needs SIGALRM: without it only `mono --safe` helps against a piece that hangs."""
    def late(*_):
        raise TimeoutError("no end after 5 seconds")
    clock = hasattr(signal, "SIGALRM") and threading.current_thread() is threading.main_thread()
    if clock:
        signal.signal(signal.SIGALRM, late)
    failed = 0
    while not m.s.get("quit"):
        try:
            if clock:
                signal.setitimer(signal.ITIMER_REAL, 5, 5)
            m.frame()
            failed = 0
        except Exception as error:  # a broken pass must not end the program
            failed += 1
            if failed > 20:
                raise
            ui["say"] = "The screen had an error: %s: %s" % (type(error).__name__, error), time.monotonic() + 5
            time.sleep(0.05)
        finally:
            if clock:
                signal.setitimer(signal.ITIMER_REAL, 0)


def unsent():
    """What was written but never read by the model: the messages still waiting, and the text in the box."""
    with m.s["lock"]:
        waiting = list(m.s["agent"]["queue"])
        m.s["agent"]["queue"].clear()
    text = m.composer("unsent")
    return "\n\n".join(waiting + [text] * bool(text.strip())) if waiting else text


def close():
    m.term("close")
