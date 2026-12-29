"""Draws the screen with a made-up chat, in another process, and gives it as text: to see a change, and the check before it goes live."""
import os, time


def selfdraw():
    """Returns the screen as text, first alone and then with a question, or raises what went wrong."""
    if not m.checking():  # with the made-up chat in m.s the living screen would stand still
        return m._selfcheck()
    m.s["tty_out"] = os.open(os.devnull, os.O_WRONLY)  # colors are only used when it is sent
    items = [{"n": 1, "kind": "user", "text": "Hello"}, {"n": 2, "kind": "text", "text": "# Title\n\nSome **bold** words.", "done": True},
             {"n": 3, "kind": "notice", "text": "A notice", "error": True},
             *({"n": n, "kind": "try", "event": "ran", "tool": "python", "code": "print(1)\nprint(2)", "note": "count", "ok": n < 6, "result": "2", "output": "1\n2", "seconds": 2} for n in (4, 5, 6)),
             {"n": 7, "kind": "try", "own": True, "event": "ran", "tool": "python", "code": "x = 1\nx", "ok": True, "result": "1", "output": "1"}, {"n": 8, "kind": "done", "seconds": 3}]
    for w, h in ((100, 30), (40, 12), (150, 50)):
        for some in ([], items):
            m.s["ui"] = {}
            m.s["agent"] = {"id": "sample", "cwd": os.getcwd(), "model": "sample", "busy": True, "started": time.monotonic() - 3, "percent": 82,
                            "queue": ["and then this"], "items": some, "question": None}
            for text, ask in (("", None), ("hello\nwörld 日本", {"text": "Go on?", "kind": "sample"}), ("", {"text": "Which?", "kind": "", "choices": ["red", "blue"]}), ("/", None), ("/model ", None), ("/for x in range(3):\n    print(x)", None)):
                m.s["agent"]["question"] = ask
                m.frame("draw", w, h)
                m.composer("set", text)
                m.menu("typed")
                grid, caret = m.frame("draw", w, h)
                assert len(grid) == h and all(len(row) == w for row in grid), "the grid has the wrong size"
                if w == 100 and some and not text:
                    print("\n".join("".join(cell[0] for cell in row).rstrip() for row in grid))
                m.draw("send", grid, caret, True)
            m.composer("clear")
            m.s["ui"]["list"] = None
            m.s["agent"]["busy"] = False
            m.frame("expand")
            m.frame("draw", w, h)
            m.splash()
            m.draw("send", *m.frame("draw", w, h), True)
            assert m.s["ui"]["splash"], "the splash cannot be drawn"
    assert m.keys(b"\x1b[13;2ua")[0] == [("key", "shift+enter"), ("text", "a")], "keys are read wrongly"
    return True
