"""The model's reasoning: `Thinking 3.2s` with its last rows in a window, then `Thought 3.2s`, that opens to all of it."""
import time

SOON, WAIT = 0.5, 1.2  # what is over sooner is not shown


def since(what):
    """Seconds since this began to be so, counted by the screen."""
    ui, now = m.s["ui"], time.monotonic()
    if not ui.get("since") or ui["since"][0] != what:
        ui["since"] = (what, now)
    return now - ui["since"][1]


def spent(it, key):
    """How long it took, or 0 when it is too short to be shown."""
    if it.get("done"):
        return it["seconds"] if (it.get("seconds") or 0) >= 1 else 0
    seconds = since(key)
    return seconds if seconds >= SOON else 0


def thought(it, key, width, live=False, place=None):
    """The row of a thought and its window or, when it is open, the text. it is None while the model has not begun.
    With a place it stands between two runs of a group, beside their line."""
    e = m.piece("entry")
    pad = [["  ", "soft"], *([[e.SIDE, "border"]] if place else [])]
    if it is None:
        seconds = since(key)
        return [] if seconds < WAIT else [e.line(pad, [["Waiting", "shimmer warn"], [f" {e.span(seconds)}", "warn"]])]
    seconds, text = spent(it, key), str(it.get("text") or "").strip()
    if not seconds:
        return []
    act = ("open", key) if text else None
    word = [[f"Thought {e.span(seconds)}", "side"]] if it.get("done") else [["Thinking", "shimmer warn"], [f" {e.span(seconds)}", "warn"]]
    rows = [e.line(pad, word, act)]
    if text and key in m.s["ui"]["open"]:
        rows += e.block([[s for x in text.split("\n") for s in m.piece("wrap").spans([[x, "side italic"]], max(8, width - 8))]], key, [*pad, ["  ", "soft"]])
    elif live and text:
        side = [*pad, [e.SIDE, "border" if it.get("done") else "warn"]]
        rows += [e.line(side, [[x, "side"]], act) for x in m.piece("window").prose(key, str(it["text"]), max(8, width - 6), it.get("done"))]
    return rows
