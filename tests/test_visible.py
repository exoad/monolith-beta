"""Everything on the screen can be read and told apart: with weak sight, with a color weakness, and with 256 colors.

It looks at the real colors of theme and at whole screens as the program draws them."""
import os
import sys
import threading
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from color import WEAK, apart, contrast, cube, seen  # noqa: E402
from test_content import DONE, Pieces, numbered, ran, spawned, story  # noqa: E402

GREYS = ("text", "soft", "hint")
COLORS = ("error", "keyword", "string", "add", "warn", "number", "builtin", "tool", "input", "side")
GROUNDS = ("base", "opened", "band")
DIFF = ("add_bg", "remove_bg")
LINES = set("╭─╮│╰╯├┤└ ")
# what must never be mistaken for the other
PAIRS = {"failed and worked": ("error", "string"), "running and failed": ("warn", "error"), "a finished and a failed joint": ("border", "error"), "a finished and a running joint": ("border", "warn"), "added and removed": ("add", "error"), "a name and a string": ("tool", "string"),
         "a string and a number": ("string", "number"), "a string and running": ("string", "warn")}


def screens():
    """(name, grid) of the program in many states, drawn by its own pieces."""
    def fresh(items, w=90, h=60, **agent):
        m = Pieces(numbered(items))
        m.s.update(version=0, lock=None, tools=["fetch"], queue=[], edits=1, bare={"fetch", "sh"}, source={"fetch": "", "sh": "", "tail": ""}, local=threading.local(), user={"space": {"files": ["a.py"]}, "busy": 0})
        m._handle = m._function = lambda name: getattr(m, name)
        m.fetch = lambda url: "Download a page."
        m.s["agent"].update({"id": "a", "cwd": "/tmp", "model": "one", "busy": False, "started": time.monotonic(), "percent": 40, "queue": [], "question": None}, **agent)
        m.loaded["config"] = type("Config", (), {"config": staticmethod(lambda: {"models": {"one": {}, "two": {}}}), "shown": staticmethod(lambda models, key: key)})
        m.loaded["programs"] = type("Programs", (), {"programs": staticmethod(lambda: ["node"])})
        m.loaded["save_draft"] = type("Draft", (), {"save_draft": staticmethod(lambda text: None)})
        return m
    text = {"kind": "text", "done": True, "text": "# Title\n\nSome **bold** `code` and [a link](https://a.example).\n\n| Name | Count |\n|---|---|\n| a | 12 |\n\n- one\n- two\n\n> quoted\n\n```python\n"
            "def f(a, b=1):\n    # why\n    return 'x' if a else None\n```"}
    noisy = ran(0, "for a in range(3):\n    print(a)", "ERROR: no\nWARNING: old\nsaved /tmp/a.mp3 in 12 s\n{'a': 1}\nhttps://a.example/x\nOK", seconds=2)
    child = [ran(i, f'read("{i}.txt")', "a\nb") for i in range(7)]
    mine = lambda code, output="", ok=True, **more: {**ran(0, code, output, ok, output.split("\n")[-1]), "own": True, "calls": [], "seconds": 2, **more}
    chat = [{"kind": "user", "text": "please"}, {"kind": "thought", "text": "Let me see.", "done": True, "seconds": 2.0}, noisy, ran(0, 'sh("ls -la | head")', "", False, "exit 1"),
            spawned(0, "count", numbered(child)), text]
    for it in chat:
        it.pop("n", None)
    full = chat + [{**DONE, "running": ["server"], "files": [{"path": "a.py", "add": 1, "del": 1, "rows": [[1, " ", "a = 0"], [2, "-", "a = 1"], [2, "+", "a = 2"], [3, "+", "'text'"]]}]}]
    m = fresh(full)
    yield "a chat", m.frame("draw", 90, 80)[0]
    m.s["ui"]["open"] = {r["act"][1] for r in m.transcript(86) if r["act"] and r["act"][0] == "open"}
    m.frame("draw", 90, 120)
    yield "everything opened", m.frame("draw", 90, 120)[0]
    m.s["ui"]["marked"] = next(r["act"] for r in m.s["ui"]["rows_now"] if r["act"])
    yield "a chosen row", m.frame("draw", 90, 120)[0]
    for n, r in enumerate(m.s["ui"]["rows_now"]):
        if r["act"] and any(x[0] == "└ " for x in r["spans"]):  # a joint on the ground of a chosen row
            m.s["ui"]["marked"] = r["act"]
            yield "a chosen result %d" % n, m.frame("draw", 90, 120)[0]
    m = fresh([mine("x = [1, 'a']"), mine("for f in files:  # all\n    print(f, len(f))\n", "a.py 4\nb.py 4"), mine("get(1", "Traceback\nNameError: no", False), mine("fetch('u')", running=True, ok=None)], user=1)
    m.s["user"].update(busy=1, started=time.monotonic() - 3)
    yield "the user's own Python", m.frame("draw", 90, 30)[0]
    m = fresh(story())
    m.s["ui"]["open"] = {r["act"][1] for r in m.transcript(68) if r["act"]}
    yield "a long story", m.frame("draw", 72, 300)[0]
    script = lambda note, ok=True: {**ran(0, "x", "a\nb" if ok else "KeyError: 'a'", ok, "b" if ok else "KeyError: 'a'"), "code": "a = 1\nprint(a)", "note": note, "calls": []}
    many = [{"kind": "user", "text": "go"}, *(script(f"step {i}", i % 4 != 0) for i in range(14)), {"kind": "thought", "text": "hm", "done": True, "seconds": 3.0}, script("one", False), script("two", False), script("three"), {**DONE, "kept": "a chat"}]
    for it in many:
        it.pop("n", None)
    m = fresh(many)
    yield "a group", m.frame("draw", 90, 40)[0]
    m.frame("event", ("key", "tab"))
    m.frame("event", ("key", "down"))
    m.frame("event", ("key", "enter"))
    yield "one of a group opened", m.frame("draw", 90, 40)[0]
    m.frame("event", ("key", "shift+down"))
    m.frame("event", ("key", "shift+down"))
    yield "rows selected with the keys", m.frame("draw", 90, 40)[0]
    m.frame("event", ("key", "ctrl+o"))
    yield "a group, all opened", m.frame("draw", 90, 200)[0]
    live = [{"kind": "user", "text": "go"}, spawned(0, "count", numbered([ran(0, 'sh("x")', "", None, "", running=True)]), running=True, ok=None)]
    yield "at work", fresh(live, busy=True, queue=["and then this"]).frame("draw", 90, 30)[0]
    m = fresh([])
    yield "the start", m.frame("draw", 90, 30)[0]
    for ago in (1, 2, 3.5, 6):  # the light on the name, and at rest
        m.s["ui"]["splash"].update(at=time.monotonic() - 1, since=time.monotonic() - ago)
        yield "the start after %s" % ago, m.frame("draw", 90, 30)[0]
    for typed in ("/", "/model ", "/for f in files:  # all\n    x = fetch(f, 'a', wait=1)\n    None", "/fetch("):
        m.composer("set", typed)
        m.menu("typed")
        yield "the list for " + typed, m.frame("draw", 90, 30)[0]
    m = fresh([{"kind": "user", "text": "go"}], busy=True, question={"text": "Install numpy?", "kind": "x"})
    yield "a question", m.frame("draw", 90, 30)[0]


class Visible(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        table = Pieces().theme()
        cls.depths = {"24 bit": {k: v[0] for k, v in table.items()}, "256 colors": {k: cube(v[1]) for k, v in table.items()}}
        cls.screens = list(screens())

    def each(self):
        for depth, colors in self.depths.items():
            with self.subTest(depth):
                yield colors

    def least(self, colors, ink, ground, ratio):
        self.assertGreaterEqual(round(contrast(colors[ink], colors[ground]), 2), ratio, (ink, ground))

    def test_nothing_else_is_in_the_theme(self):
        names = {*GREYS, *COLORS, *GROUNDS, *DIFF, "shine", "border", "glow1", "glow2", "glow3", "glow4"}
        self.assertEqual(set(self.depths["24 bit"]), names)

    def test_the_number_of_256_is_worked_out(self):
        color = Pieces().piece("theme").color
        for value in ("fe8019", "fe8019 5"):  # as written now, and as older themes have it, with a nonsense number
            self.assertEqual(color(value), ((254, 128, 25), 208))

    def test_three_greys(self):
        for colors in self.each():
            for ink, ratio in zip(GREYS, (12, 7, 4.5)):
                self.least(colors, ink, "base", ratio)
            for a, b in zip(GREYS, GREYS[1:]):
                self.least(colors, a, b, 1.5)

    def test_grounds_stand_off(self):
        for colors in self.each():
            for a, b in zip(GROUNDS, GROUNDS[1:]):
                self.least(colors, a, b, 1.35)
            self.least(colors, "band", "base", 1.5)
            for name in (*GROUNDS, *GREYS, "border", "glow1", "glow2", "glow3", "glow4"):
                self.assertLessEqual(max(colors[name]) - min(colors[name]), 4, name + " is not neutral")

    def test_no_blue(self):
        import colorsys
        for colors in self.each():
            for name, rgb in colors.items():
                hue = colorsys.rgb_to_hls(*(c / 255 for c in rgb))[0]
                self.assertFalse(max(rgb) - min(rgb) > 6 and 0.53 < hue < 0.75, name)

    def test_lines(self):
        for colors in self.each():
            for name in ("border", "glow4", "glow3", "glow2", "glow1"):
                self.least(colors, name, "base", 3)
            for name in ("border", "error", "warn"):  # the joints: finished, failed, running
                for ground in ("base", "opened"):
                    self.least(colors, name, ground, 3)

    def test_colored_text(self):
        for colors in self.each():
            for ink in COLORS:
                self.least(colors, ink, "base", 7)
                for ground in ("opened", "band"):
                    self.least(colors, ink, ground, 4.5)

    def test_the_light_is_always_readable(self):
        m = Pieces()
        table, ink = m.theme(), m.piece("draw").ink
        for n in range(33):
            for ends in ("warn:shine", "warn:error", "warn:text", "warn:number", "warn:string", "warn:input", "warn:soft"):
                rgb, index = ink(f"mix:{ends}:{n}", table)
                for color, page in ((rgb, table["base"][0]), (cube(index), cube(table["base"][1]))):
                    for eyes in WEAK:
                        there = [round(255 * (12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055)) for c in seen(color, eyes)]
                        self.assertGreaterEqual(contrast(there, page), 4.5, (ends, n, eyes))
        self.assertGreaterEqual(len({ink(f"mix:warn:shine:{n}", table)[1] for n in range(33)}), 4)

    def test_meanings_stay_apart(self):
        for colors in self.each():
            for what, (a, b) in PAIRS.items():
                for eyes in WEAK:
                    far, light = apart(colors[a], colors[b], eyes)
                    self.assertTrue(far >= 15 or light >= 12, f"{what}, {eyes}: {far:.1f}, lightness {light:.1f}")

    def test_every_cell_of_every_screen(self):
        for colors in self.each():
            for name, grid in self.screens:
                seen = set()
                for line in grid:
                    seen |= {(style, ground, char in LINES) for char, style, ground in line if char.strip()}
                for style, ground, is_line in seen:
                    ink = next((w for w in style.split() if w in colors or w.startswith("mix:")), None)
                    self.assertIsNotNone(ink, (name, style))
                    if ink.startswith("mix:"):
                        continue  # see test_the_light_is_always_readable
                    self.assertIn(ground, colors, name)
                    self.least(colors, ink, ground, 3 if is_line or ink == "border" or ink.startswith("glow") else 4.5)

    def test_never_color_alone(self):
        shown = {name: ["".join(c[0] for c in line) for line in grid] for name, grid in self.screens}
        self.assertTrue(any("exit 1" in line for line in shown["a chat"]))
        self.assertTrue(any("running" in line for line in shown["at work"]))
        self.assertTrue(any("failed 2 times" in line for line in shown["a group"]))
        self.assertTrue(any("<CR> to close" in line for line in shown["one of a group opened"]))
        opened = "\n".join(shown["everything opened"])
        self.assertRegex(opened, r"- +a = 1")
        self.assertRegex(opened, r"\+ +a = 2")
        for name in ("a chosen row", "one of a group opened", "the list for /", "the list for /model ", "a question"):
            grid = dict(self.screens)[name]
            chosen = [c for line in grid for c in line if c[2] == "band" and c[0].strip()]
            self.assertTrue(any("bold" in c[1] for c in chosen), name)
        links = [c for line in dict(self.screens)["a chat"] for c in line if "underline" in c[1]]
        self.assertEqual("".join(c[0] for c in links), "a link")

    def test_your_message_is_the_only_band(self):
        for line in dict(self.screens)["a chat"]:
            if any(c[2] == "band" for c in line):
                self.assertIn("please", "".join(c[0] for c in line))
                self.assertTrue(all("bold" in c[1] and c[1].startswith("text") for c in line if c[0].strip()))


if __name__ == "__main__":
    unittest.main()
