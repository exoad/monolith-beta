"""The empty chat: the name comes and goes softly, never costs a key, and nothing depends on it."""
import fcntl, json, os, struct, sys, termios, time, unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_close  # noqa: E402
from test_input import Fake  # noqa: E402

NAME = "m o n o l i t h"


class Drawn(unittest.TestCase):
    def setUp(self):
        self.now = time.monotonic()
        for one in (patch.dict(os.environ, {"COLORTERM": "truecolor", "NO_COLOR": ""}), patch("time.monotonic", lambda: self.now)):
            one.start()
            self.addCleanup(one.stop)
        self.fresh()

    def fresh(self, items=(), **config):
        self.m = Fake()
        self.m.config = lambda: config
        self.m.s["agent"]["items"] = list(items)
        self.m.ui["splash"] = None

    def after(self, seconds, w=80, h=24):
        self.now += seconds
        return "\n".join(self.m.screen(w, h))

    def rest(self):
        self.after(0)
        return self.after(1)

    def test_it_goes_with_the_first_key_and_comes_back(self):
        for data, text in ((b"H", "H"), (b"\x1b[200~two\nrows\x1b[201~", "two\nrows"), ("é".encode(), "é")):
            self.fresh()
            self.assertIn(NAME, self.rest())
            self.m.type(data)
            self.assertEqual((self.m.composer("get"), self.m.sent), (text, []))
            self.assertIn(text.split("\n")[0], self.after(0))  # at once, not after the way
            page = self.after(0.5).split("\n")
            self.assertIsNone(self.m.ui["splash"])
            self.assertFalse("".join(page[:16]).strip())
            self.m.composer("clear")
            self.after(0)
            self.assertIn(NAME, self.after(0.2))
            self.assertIn("mix:base:soft", {c[1].rpartition(":")[0] for line in self.m.grid for c in line})  # softly
            self.assertIn(NAME, self.after(0.5))

    def test_never_between_sending_and_the_message(self):
        self.m.type(b"hello")
        self.after(0), self.after(1)
        self.m.s["agent"]["busy"] = True
        self.m.type(b"\r")
        for _ in range(9):
            self.assertNotIn("m o", self.after(0.1))

    def test_a_new_theme_repaints_everything(self):
        wrote, m = [], self.m
        m.term = lambda do, arg=None: (80, 24) if do == "size" else wrote.append(arg)
        self.after(1), m.draw("send", m.grid, m.caret), m.draw("send", m.grid, m.caret)
        self.assertEqual(len(wrote), 1)  # nothing new, nothing sent
        m.theme = lambda old=m.theme: {**old(), "base": ((1, 2, 3), 16), "add": ((4, 5, 6), 17)}
        m.draw("send", m.grid, m.caret)
        self.assertEqual((wrote[1].count("48;2;1;2;3") >= 24, "]12;#040506" in wrote[1]), (True, True))

    def test_over_a_chat(self):
        self.fresh([{"kind": "user", "text": "x"}])
        self.m.rows = [dict(spans=[["row", "text"]], bg=None, act=("open", 1), hot=1)]
        self.m.act = lambda what: self.fail("opened something unseen")
        self.assertIn("row", self.rest())
        self.m.splash()
        self.assertNotIn("row", self.rest())
        self.m.type(b"\x1b[<35;5;3M\x1b[I")
        self.assertIn(NAME, self.rest())  # the mouse alone does nothing
        self.m.type(b"\x1b[<0;5;3M")
        self.after(0.5)
        self.m.type(b"\x1b[<0;5;3m")
        self.assertIn("row", self.rest())
        self.m.splash()
        self.rest()
        self.m.s["agent"]["items"].append({"kind": "text", "text": "news"})  # never hidden
        self.assertIn("row", self.rest())

    def test_the_box_stands_still_at_every_size(self):
        for w, h in ((40, 10), (60, 20), (100, 30), (160, 50), (12, 4), (3, 2)):
            self.fresh()
            box = self.after(0, w, h).split("\n")[-4:]
            for i in range(24):
                shown = self.after(0.04, w, h).split("\n")
                self.assertEqual((len(shown), {len(line) for line in self.m.grid}), (h, {w}))
                self.assertTrue(h < 10 or shown[-4:] == box)
            self.m.type(b"a")
            for i in range(12):
                w = max(3, w - 3)  # a resize in the middle
                self.after(0.04, w, h)
                self.assertEqual({len(line) for line in self.m.grid}, {w})
            self.assertIsNone(self.m.ui["splash"])

    def test_a_question_does_not_move_it(self):
        row = [NAME in line for line in self.rest().split("\n")].index(True)
        self.m.s["agent"]["question"] = {"text": "How long?", "kind": "", "choices": ["a", "b", "c"], "only": True}
        shown = self.rest()
        self.assertEqual([NAME in line for line in shown.split("\n")].index(True), row)
        self.assertNotIn("Ask anything", shown)

    def test_turning_back_in_the_middle_does_not_jump(self):
        self.after(0), self.after(0.25)
        place = lambda: self.m.piece("splash").place(self.m.ui["splash"], self.now, 24)
        here = place()
        self.m.type(b"a")
        self.assertAlmostEqual(place(), here)
        self.assertGreater(here, 0.2)

    def test_no_color_stands_still(self):
        with patch.dict(os.environ, {"NO_COLOR": "1"}):
            first = self.after(0)
            grid = self.m.grid
            self.assertIn(NAME, first)
            for _ in range(8):
                self.after(0.4)
                self.assertEqual(self.m.grid, grid)
            self.m.type(b"a")
            self.assertIsNone(self.m.ui["splash"])

    def test_the_hint(self):
        self.assertIn("Ask anything, or / for commands", self.after(0, 40, 10))
        self.assertNotIn("Ask anything,", self.after(0, 30, 10))

    def test_switched_off(self):
        self.fresh(splash=False)
        self.assertNotIn("m o", self.rest())
        self.m.splash()
        self.assertIn(NAME, self.rest())

    def test_a_faulty_one(self):
        self.m.splash = lambda *args: 1 / 0
        self.m.type(b"H")
        self.assertIn("H", self.after(0))


class Real(test_close.Close):
    """In a terminal, with the whole program."""

    def test_the_first_key(self):
        self.start()
        self.read(0.6)
        self.type("H")
        self.read(0.8)
        self.seen = b""
        self.read(1)
        self.assertEqual(self.seen, b"")  # gone, it costs nothing

    def test_keys_before_the_first_picture(self):
        for wait in (0.02, 0.06, 0.1, 0.14, 0.18, 0.25):
            with self.subTest(wait=wait):
                self.start(wait=False)
                self.read(wait)
                self.type("early é")
                self.until("\x1b[?2026l")
                self.read(0.8)
                self.type("\x03")  # keeps it as the draft
                self.read(0.1)
                self.type("\x03")
                self.ended()
                self.assertEqual((self.home / "draft.txt").read_text(), "early é")

    def test_resize(self):
        self.start()
        self.type("H")
        for w in (40, 160, 60):
            fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("4H", 10, w, 0, 0))
            self.read(0.1)
        self.read(0.6)
        before = len(self.seen)
        for w in (61, 60):  # there and back at once: the terminal has moved its rows, so all is drawn again
            fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("4H", 10, w, 0, 0))
        self.read(0.4)
        self.assertGreater(len(self.seen) - before, 600)
        self.type("\x03\x03")
        self.ended()

    def test_24_bit_only_when_the_terminal_says_so(self):
        with patch.dict(os.environ, {"COLORTERM": "", "NO_COLOR": ""}), patch.object(test_close.os, "execv", lambda path, words: os.execve(path, words, {**os.environ, "TERM": "xterm-256color"})):
            self.start()
        self.assertIn(b"\x1bP$qm\x1b\\", self.seen)
        shown = self.seen.split(b"\x1b[2J")[1]
        self.assertTrue(b"48;5;232" in shown and b"48;2;" not in shown)
        self.type("\x1bP1$r0;48;2;1;2;3m\x1b\\")
        self.until("48;2;12;12;15")
        self.type("\x03\x03")
        self.ended()
        self.assertFalse((self.home / "draft.txt").exists() and (self.home / "draft.txt").read_text())

    def test_a_faulty_piece(self):
        (self.home / "pieces").mkdir()
        for code in ("def splash(*args):\n    raise ValueError('no')\n", "def splash(*args):\n    raise SystemExit(3)\n", "this is not python"):
            (self.home / "pieces" / "splash.py").write_text(code)
            self.start()
            self.type("H")
            self.until("failed" if "def" in code else "was skipped")
            self.type("\x03\x03")
            self.ended()

    def test_not_with_a_draft_or_an_earlier_chat(self):
        (self.home / "draft.txt").write_text("my draft")
        self.start(draft=True)
        self.until("my draft")
        self.read(0.5)
        self.assertNotIn(b"m o", self.seen)
        self.type("\x15\x03\x03")
        self.ended()
        (self.home / "sessions").mkdir()
        (self.home / "sessions" / "20260101-000000-aaaa.jsonl").write_text(json.dumps({"id": "20260101-000000-aaaa", "cwd": "/", "when": 1, "title": "x"}) + "\n"
                                                                           + json.dumps({"item": {"n": 1, "kind": "user", "text": "from before"}}) + "\n")
        self.start(words=["--resume"])
        self.until("from before")
        self.read(0.5)
        self.assertNotIn(b"m o", self.seen)


for name in [n for n in dir(test_close.Close) if n.startswith("test_")]:
    setattr(Real, name, None)  # only its helpers

if __name__ == "__main__":
    unittest.main()
