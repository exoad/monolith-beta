"""Keys, writing, scrolling, commands, questions, and the light, without a terminal."""
import os
import pathlib
import re
import tempfile
import threading
import time
import types
import unittest
import unittest.mock

HERE = re.sub(r"(\s)", r"\\\1", pathlib.Path(__file__).resolve().as_posix().partition(":")[2])  # this file as "/a/b.py" on Windows: there on this drive, D: too
TOP = "/" + HERE[1:].partition("/")[0]
GONE = "nope" + os.urandom(6).hex()  # no folder has this name, on no disk
PIECES = pathlib.Path(__file__).resolve().parents[1] / "monolith" / "pieces"
MINE = "theme term keys draw composer menu status scroll frame selfdraw copy cells wrap splash config user highlight tail entry guard quit link short".split()


class Fake:
    """Enough of `m` to run the screen pieces without the rest."""

    def __init__(self):
        self.sent, self.answers, self.copied = [], [], []
        blank = lambda: {"id": "a", "cwd": "/tmp", "model": "one", "busy": False, "started": 0, "percent": 0, "queue": [], "items": [], "question": None, "space": {}}
        spaces, self.did = {}, []  # what of the user's Python would run in a thread
        self.s = {"ui": {}, "lock": threading.RLock(), "version": 0, "windows": os.name == "nt", "edits": 1, "agent": blank(), "home": pathlib.Path("/nowhere"), "local": threading.local(),
                  "live": spaces, "source": {name: "" for name in MINE}, "tools": [], "bare": {"quit"}, "user": blank()}
        self._handle, self._function = lambda name: getattr(self, name), lambda name: spaces[name][name]
        self.piece = lambda name: types.SimpleNamespace(**spaces[name])
        for name in MINE:
            space = spaces[name] = {"m": self}
            own = PIECES.parent / "windows" / (name + ".py")
            exec(compile((own if os.name == "nt" and own.exists() else PIECES / (name + ".py")).read_text("utf-8"), name, "exec"), space)
            setattr(self, name, space[name])
        spaces["user"].update(_work=self.work, threading=types.SimpleNamespace(current_thread=int, main_thread=int, Thread=lambda target, args, daemon: types.SimpleNamespace(start=lambda: target(*args))))
        self.piece("attempt") if "attempt" in spaces else spaces.update(attempt={"blank": lambda agent: {"kind": "try", "calls": []}}, model={"fail": ValueError})
        self.touch = lambda item=None, agent=None: self.s["agent"]["items"].append({"n": 99, **item}) if item else None
        self.rows = [row("page")]
        self.transcript = lambda width: list(self.rows)
        self.term = lambda do, arg=None: (80, 24) if do == "size" else b""
        self.send, self.answer, self.clipboard = self.sent.append, self.answers.append, self.copied.append
        self.checking = lambda: True  # selfdraw draws here
        self.stop = lambda agent=None, wait=0: agent is self.s["user"] or self.sent.append("STOPPED")
        self.stop_programs = lambda: self.sent.append("ENDED") or ["node"]
        self.programs = lambda: [] if "ENDED" in self.sent else ["node"]
        self.save_draft = lambda text: None
        self.opened = []
        self.new_agent = lambda resume=None: self.opened.append(resume)
        self.sessions = lambda: [{"id": "x", "title": "Fix the parser", "when": 0, "cwd": "/w/shop"},
                                 {"id": "y", "title": "Write the docs", "when": 0, "cwd": "/w/site"}]
        self.config = lambda new=None: {"models": {"one": {}, "two": {}}}
        self.pieces = lambda: [{"name": "sh", "doc": "Runs a command", "changed": False, "made_by_agent": False, "when": 0, "version": 1}]
        self.show = lambda name: "def sh():\n    pass"
        self.set_model = lambda name: self.s["agent"].update(model=name)
        self.screen()

    def work(self, me, chat, code):
        self.did.append(code)
        me["busy"] = 0
        if code.partition("(")[0] in self.piece("user")._own():
            self.touch({"kind": "try", "own": True, "code": code, "call": code, "calls": [], "ok": True, "running": False, "output": eval(code, me["space"])})

    def type(self, data):
        for event in self.keys(data, True)[0]:
            self.frame("event", event)
        return self.screen()

    def screen(self, w=80, h=24, passes=1):
        for _ in range(passes):
            self.scroll("step") if "top" in self.s["ui"] else None
            self.grid, self.caret = self.frame("draw", w, h)
        return ["".join(c[0] for c in line) for line in self.grid]

    ui = property(lambda self: self.s["ui"])
    text = property(lambda self: self.s["ui"]["edit"]["text"])
    kind = property(lambda self: (self.s["ui"]["list"] or {}).get("for"))
    said = property(lambda self: (self.s["ui"]["say"] or [""])[0])


def row(text, **more):
    return dict({"spans": [["  " + text, "text"]], "bg": None, "act": None, "hot": None}, **more)


class Keys(unittest.TestCase):
    def test_names(self):
        keys = Fake().keys
        for data, name in ((b"\x1b[13;2u", "shift+enter"), (b"\x1b[27;2;13~", "shift+enter"), (b"\x1b\r", "alt+enter"), (b"\n", "ctrl+j"),
                           (b"\x1b[122;6u", "ctrl+shift+z"), (b"\x1b[1;2D", "shift+left"), (b"\x1bb", "alt+left"), (b"\x17", "ctrl+w"),
                           (b"\x1b[27u", "esc"), (b"\x1b", "esc"), (b"\x1bOA", "up"), (b"\x1b\x7f", "alt+backspace"), (b"\x1b[5~", "pageup"),
                           (b"\x1bO", "alt+shift+o"), (b"\x1b[Z", "shift+tab")):
            self.assertEqual(keys(data, True)[0], [("key", name)], data)

    def test_cut_anywhere(self):
        keys, data = Fake().keys, "é日\x1b[<35;3;4M\x1b[200~a\r\nb\x1b[201~\x1b[13;2u\x1b]11;rgb:0/0/0\x07x".encode()
        got, rest = [], b""
        for i in range(len(data)):
            events, rest = keys(rest + data[i:i + 1])
            got += events
        self.assertEqual((got, rest), ([("text", "é"), ("text", "日"), ("move", 2, 3), ("paste", "a\nb"), ("key", "shift+enter"), ("text", "x")], b""))


    def test_the_terminal_says_that_it_keeps_24_bit(self):
        keys, said = Fake().keys, b"\x1bP1$r0;48;2;1;2;3m\x1b\\"
        for cut in range(3, len(said)):  # also when it comes in two parts with a pause between them
            events, rest = keys(b"a" + said[:cut], cut > 4)
            self.assertEqual((events, keys(rest + said[cut:] + b"b")), ([("text", "a")], ([("deep", True), ("text", "b")], b"")))
        for other in (b"\x1bP1$r0;48;5;16m\x1b\\", b"\x1bP0$r\x1b\\", b"\x1bP1$r0;48:2::1:2:3m\x1b\\"):
            self.assertEqual(keys(other)[0], [("deep", True)] if b":2:" in other else [])


class Writing(unittest.TestCase):
    def test_new_lines_never_send(self):
        m = Fake()
        m.type(b"a\x1b[13;2ub\x1b\rc\nd\\\r")
        self.assertEqual((m.text, m.sent), ("a\nb\nc\nd\n", []))
        m.type(b"e\r")
        self.assertEqual((m.text, m.sent), ("", ["a\nb\nc\nd\ne"]))

    def test_long_paste(self):
        m = Fake()
        m.type(b"see \x1b[200~" + b"line\n" * 20 + b"\x1b[201~")
        self.assertIn("[pasted 20 lines]", "".join(m.screen()))
        self.assertEqual((m.composer("get"), m.sent), ("see " + "line\n" * 20, []))
        m.type(b"\x7f")
        self.assertEqual(m.text, "see ")

    def test_a_paste_opens_with_a_key(self):
        m = Fake()
        m.type(b"\x1b[200~" + b"line\n" * 20 + b"\x1b[201~\x0f")
        self.assertEqual(m.text, "line\n" * 20)

    def test_a_key_that_comes_in_two_parts(self):
        m, came = Fake(), [b"\x1b", b"", b"[A", b"\x1b", b"", b"", b""]
        m.term = lambda do, arg=None: (80, 24) if do == "size" else (time.sleep(0.03 if len(came) < 4 else 0), came.pop(0) if came else b"")[1] if do == "read" else None
        got, event = [], m.frame.__globals__["event"]
        m.frame.__globals__["event"] = lambda ui, one: got.append(one)
        for _ in range(7):
            m.frame()
        self.assertEqual(got, [("key", "up"), ("key", "esc")])
        m.frame.__globals__["event"] = event

    def test_words_and_undo(self):
        m = Fake()
        m.type(b"one two three\x17")
        self.assertEqual(m.text, "one two ")
        m.type(b"\x1a")
        self.assertEqual(m.text, "one two three")
        m.type(b"\x1bz")
        self.assertEqual(m.text, "one two ")
        m.type(b"\x19\x1b[1;2D\x1b[1;2DX")
        self.assertEqual(m.text, "one two thrX")

    def test_one_step_per_visible_character(self):
        m = Fake()
        m.type("a👨‍👩‍👧e\u0301".encode() + b"\x7f\x7f")
        self.assertEqual(m.text, "a")

    def test_rows(self):
        m = Fake()
        m.type(b"abcd " * 60)
        m.ui["edit"]["width"] = 14
        rows = m.composer("rows")
        self.assertEqual("".join(m.text[a:b] for a, b, _ in rows), m.text)
        self.assertFalse([r for r in rows if r[2] and r[2][0][2] == " "])

    def test_the_draft_survives_an_earlier_message(self):
        for undo in (True, False):
            m = Fake()
            m.type(b"old message\r")
            m.type(b"my draft")
            m.type(b"\x1b[A")
            self.assertEqual(m.text, "old message")
            m.type(b"!")
            m.type(b"\x1a\x1a" if undo else b"\r")
            self.assertEqual((m.text, m.sent[1:]), ("my draft", [] if undo else ["old message!"]))

    def test_history_only_from_the_first_row(self):
        m = Fake()
        m.type(b"first\r" + b"word " * 40 + b"\x1b[A")
        self.assertTrue(m.text.startswith("word"))
        m.type(b"\x1b[A" * 5)
        self.assertEqual(m.text, "first")
        m.type(b"\x1b[B")
        self.assertTrue(m.text.startswith("word"))

    def test_quitting_keeps_the_text(self):
        m = Fake()
        m.type(b"half a thought\x03")
        self.assertEqual(m.text, "")
        m.type(b"\x03")
        self.assertEqual((m.text, m.s["quit"]), ("half a thought", True))

    def test_words_between_two_ctrl_c(self):
        m = Fake()
        m.type(b"first\x03second\x03")
        self.assertFalse(m.s.get("quit"))

    def test_take_back_a_waiting_message(self):
        m = Fake()
        m.s["agent"].update(busy=True, queue=["one", "two"])
        self.assertTrue(any("next: two" in line for line in m.screen()))
        m.type(b"\x1b[A")
        self.assertEqual((m.text, m.s["agent"]["queue"]), ("two", ["one"]))


class Scroll(unittest.TestCase):
    def setUp(self):
        self.m = Fake()
        self.m.s["agent"]["items"] = [{"n": 1, "kind": "user", "text": "x"}]
        self.m.rows = [row("line %d" % i, act=("open", i), hot=i) for i in range(100)]
        self.show()

    def show(self, w=80):
        return [line.strip() for line in self.m.screen(w, 24, 12)]

    def click(self, y, act):
        self.m.act = act
        self.m.type(b"\x1b[<0;10;%dM\x1b[<0;10;%dm" % (y + 1, y + 1))

    def test_follows_and_stays(self):
        m = self.m
        m.rows += [row("new")]
        self.assertIn("new", self.show())
        m.scroll("by", -30)
        before = self.show()[1:18]
        m.rows += [row("more %d" % i) for i in range(9)]
        m.s["agent"]["items"] += [{"n": 2, "kind": "text", "text": "x"}]
        self.assertEqual(before, self.show()[1:18])
        self.assertTrue(any("1 new message " in line for line in self.show()))
        m.rows[2:2] = [row("grew above")] * 4
        self.assertEqual(before, self.show()[1:18])
        m.type(b"\x1b[F")
        self.assertIn("more 8", self.show())

    def test_a_clicked_row_stays(self):
        at = self.show().index("line 95")
        self.click(at, lambda act: self.m.rows.__setitem__(slice(96, 96), [row("inside")] * 20))
        self.assertEqual(self.show()[at], "line 95")
        self.m.rows += [row("later")] * 40
        self.assertEqual(self.show()[at], "line 95")
        self.click(at, lambda act: self.m.rows.__delitem__(slice(96, 156)))
        self.assertEqual(self.show()[at], "line 95")

    def grows(self, by=3):
        """New text arrives; is its last row on the screen?"""
        self.m.rows += [row("fresh %d" % i) for i in range(by)] + [row("last %d" % len(self.m.rows))]
        return self.m.rows[-1]["spans"][0][0].strip() in self.show()

    def test_a_short_chat_follows_after_opening(self):
        del self.m.rows[5:]
        at = self.show().index("line 3")
        self.click(at, lambda act: self.m.rows.insert(4, row("inside")))
        self.assertEqual(self.show()[at], "line 3")
        self.assertTrue(self.grows(40))

    def test_every_way_back_to_the_end_follows(self):
        wheel = b"\x1b[<%d;40;10M"
        up, down, m = wheel % 64, wheel % 65, self.m
        ways = {"wheel": up * 5 + down * 5, "far too much": up * 2 + down * 30, "page keys": b"\x1b[5~\x1b[6~\x1b[6~", "end": up * 9 + b"\x1b[F",
                "shift end": b"\x1b[1;2H\x1b[1;2F", "down only": down, "mark": b"\x1b[Z" + down * 12}
        for name, data in ways.items():
            with self.subTest(way=name):
                m.type(data)
                self.show()
                self.assertTrue(self.grows())

    def test_one_or_two_rows_short_is_the_end(self):
        for short in (1, 2):
            self.m.scroll("by", -3)
            self.show()
            self.m.rows += [row("grew")] * short
            self.show()
            self.m.scroll("by", 3)
            self.show()
            self.assertTrue(self.grows(), short)

    def test_one_row_at_a_time(self):
        for _ in range(12):
            self.m.scroll("by", -1)
        self.show()
        self.assertFalse(self.grows())
        for _ in range(30):
            self.m.scroll("by", 1)
        self.show()
        self.assertTrue(self.grows())

    def test_going_up_on_purpose_stays_up(self):
        for rows in (1, 2, 3):
            self.m.scroll("end")
            self.show()
            self.m.scroll("by", -rows)
            first = self.show()[1]
            self.assertFalse(self.grows())
            self.assertEqual(self.show()[1], first)

    def test_only_the_first_row_of_what_is_open_is_chosen(self):
        m = Fake()
        m.s["agent"]["items"] = [{"n": 1, "kind": "user", "text": "hi"}]
        m.rows = [row("one", act=("open", ("x", 1)), hot=("x", 1)) for _ in range(5)]
        m.screen()
        m.type(b"\x1b[Z")
        self.assertEqual(sum(any(c[2] == "band" for c in line) for line in m.grid), 1)

    def test_the_words_on_the_edge(self):
        self.m.scroll("by", -30)
        lines = self.m.screen(80, 24, 12)
        y = next(i for i, line in enumerate(lines) if "jump to latest" in line)
        x = lines[y].index("jump")
        self.m.type(b"\x1b[<0;%d;%dM\x1b[<0;%d;%dm" % (x + 3, y + 1, x + 3, y + 1))
        self.show()
        self.assertTrue(self.grows())

    def test_follows_after_open_and_close(self):
        at = self.show().index("line 97")
        self.click(at, lambda act: self.m.rows.__setitem__(slice(98, 98), [row("inside")] * 20))
        self.assertFalse(self.grows())  # it is being read
        self.click(self.show().index("line 97"), lambda act: self.m.rows.__delitem__(slice(98, 124)))
        self.show()
        self.assertTrue(self.grows())

    def test_follows_after_a_resize(self):
        for size in ((60, 14), (100, 40), (80, 24)):
            self.m.screen(*size, 12)
            self.m.rows += [row("size %d" % size[0])]
            self.assertTrue(any("size %d" % size[0] in line for line in self.m.screen(*size, 12)))

    def test_follows_when_something_above_grows(self):
        self.m.rows[10:10] = [row("block")] * 7
        self.show()
        del self.m.rows[3:9]
        self.assertTrue(self.grows())

    def test_a_question_does_not_hide_the_end(self):
        self.m.s["agent"].update(busy=True, question={"text": "Go on?", "kind": "x"})
        self.assertIn("line 99", self.show())
        self.assertTrue(self.grows())
        self.m.s["agent"]["question"] = None
        self.assertTrue(self.grows())

    def test_sending_goes_to_the_end(self):
        for busy in (False, True):
            self.m.s["agent"]["busy"] = busy
            self.m.scroll("by", -60)
            self.show()
            self.m.type(b"hello\r")
            self.show()
            self.assertTrue(self.grows())

    def test_keyboard(self):
        m, opened = self.m, set()
        m.act = lambda act: m.ui["open"].symmetric_difference_update({act[1]})
        m.type(b"\x1b[Z\x1b[Z")
        i = m.ui["marked"][1]
        self.assertIn("line %d" % i, self.show())
        chosen = [line for line in m.grid if any(c[2] == "band" and "bold" in c[1] for c in line)]
        self.assertEqual(["".join(c[0] for c in line).strip() for line in chosen], ["line %d" % i])
        for data, want in ((b"\r", {i}), (b"\x1b[C", {i}), (b"\x1b[D", set())):
            m.type(data)
            self.assertEqual(m.ui["open"], want)
        self.assertEqual(m.sent, [])

    def block(self, inside=40):
        """Line 50 opens to rows on another ground; everything else is a plain line that opens to one row."""
        m = self.m

        def transcript(width):
            out = []
            for r in m.rows:
                out.append(r)
                if r["act"] and r["act"][1] in m.ui["open"]:
                    out += [row("%s %d" % (r["act"][1], n), act=r["act"], hot=r["hot"], bg="opened") for n in range(inside)]
            return out
        m.transcript, m.act = transcript, lambda act: m.ui["open"].symmetric_difference_update({act[1]})
        m.scroll("by", -200)
        m.scroll("by", 40)
        self.show()
        return m

    def test_arrows_choose_open_read_and_close(self):
        m = self.block()
        m.type(b"\t")
        self.assertEqual(m.ui["marked"], ("open", 40))
        m.type(b"\x1b[B" * 10)
        self.assertEqual(m.ui["marked"], ("open", 50))
        self.assertIn("<CR> to open", self.show()[-1])
        before = self.show()
        m.type(b"\r")
        now = self.show()
        self.assertEqual((now[:11], now[11]), (before[:11], "50 0"))
        self.assertIn("<CR> to close", now[-1])
        for _ in range(11):
            m.type(b"\x1b[B")
        self.assertIn("50 39", self.show())  # it was read to its end
        self.assertNotIn("line 50", self.show())
        m.type(b"\r")
        self.assertEqual((m.ui["open"], self.show()), (set(), before))  # the same place
        m.type(b"\x1b[A")
        self.assertEqual(m.ui["marked"], ("open", 49))

    def test_a_click_deep_inside_closes_to_the_same_place(self):
        m = self.block()
        before = self.show()
        self.click(5, m.act)
        m.scroll("by", 20)
        self.show()
        self.click(8, m.act)
        self.assertEqual((m.ui["open"], self.show()), (set(), before))

    def test_esc_lets_go_first_and_then_stops(self):
        m = self.m
        m.s["agent"]["busy"] = True
        m.type(b"\t\x1b")
        self.assertEqual((m.sent, m.ui["marked"]), ([], None))
        self.assertIn("<Esc> to stop", self.show()[-1])
        m.type(b"\x1b")
        self.assertEqual(m.sent, ["STOPPED"])

    def test_typing_goes_into_the_box(self):
        m = self.m
        m.type(b"\tjk y")
        self.assertEqual((m.text, m.ui["marked"], m.ui["open"]), ("jk y", None, set()))

    def test_copy_what_is_chosen(self):
        m = self.block(3)
        m.type(b"\t\x03")
        self.assertEqual((m.copied, m.s.get("quit")), (["line 40"], None))
        for key in (b"\x1b[C", b"\x1b[B", b"\x1b[A", b"\x03"):
            m.type(key)
        self.assertEqual(m.copied[-1], "40 0\n40 1\n40 2")
        m.type(b"\x03")
        self.assertIn("again to quit", m.said)
        m.type(b"\x03")
        self.assertTrue(m.s["quit"])

    def test_select_with_shift(self):
        m = self.block()
        m.type(b"\t\x1b[1;2B\x1b[1;2B\x1b[1;2B\x03")
        self.assertEqual((m.copied, m.ui["picked"]), (["line 40\nline 41\nline 42"], None))
        m.type(b"\x1b[1;2A\x1b[1;2A")
        last = self.show()[m.ui["height"] - 1]
        m.type(b"\x03")
        self.assertEqual(m.copied[-1].split("\n")[-1], last)
        m.s["agent"]["busy"] = True
        m.type(b"\x1b[1;2A\x1b")
        self.assertEqual((m.ui["picked"], m.sent), (None, []))

    def test_from_message_to_message(self):
        m = self.m
        for i in (10, 11, 40, 70):
            m.rows[i] = row("message %d" % i, bg="band")
        self.show()
        for want in ("message 70", "message 40", "message 10"):
            m.type(b"\x1b[1;3A")
            self.assertEqual(self.show()[0], want)
        m.type(b"\x1b[1;3A")
        self.assertEqual(self.show()[0], "line 0")
        m.type(b"\x1b[1;3B" * 2)
        self.assertEqual(self.show()[0], "message 40")
        m.type(b"\x1b[H")
        self.assertEqual(self.show()[0], "line 0")

    def test_open_and_close_one_turn(self):
        m = self.block(2)
        for i in (30, 60):
            m.rows[i] = row("message", bg="band")
        self.show()
        m.type(b"\t\x0f")
        self.assertEqual((m.ui["open"], self.show()[0]), (set(range(31, 60)), "line 40"))
        m.type(b"\x0f")
        self.assertEqual((m.ui["open"], self.show()[0]), (set(), "line 40"))
        m.type(b"\x1b")
        m.type(b"\x0f")
        self.assertEqual(len(m.ui["open"]), 98)

    def test_a_question_does_not_take_the_keys_of_a_choice(self):
        m = self.block(2)
        m.type(b"\t")
        m.s["agent"].update(busy=True, question={"text": "Go on?", "kind": "x"})
        self.show()
        m.ui["ask"]["since"] -= 5
        m.ui["typed"] -= 5
        m.type(b"\r")
        self.assertEqual((m.answers, m.ui["open"]), ([], {40}))
        m.type(b"\x1b")
        m.type(b"\x1b[A")
        self.assertIsNotNone(m.ui["marked"])
        m.type(b"\x1b")
        m.type(b"\r")
        self.assertEqual(m.answers, [False])

    def test_other_width(self):
        self.m.scroll("by", -200)
        self.m.scroll("by", 40)
        first = self.show()[1]
        self.assertEqual(self.show(60)[1], first)

    def test_a_row_that_cannot_be_drawn(self):
        m = self.m

        def transcript(width):
            if m.ui["open"]:
                raise ValueError("a broken row")
            return list(m.rows)
        m.transcript = transcript
        before = self.show()[1:18]
        m.type(b"\x0f")
        self.assertIn("a broken row", m.said)
        self.assertEqual((self.show()[1:18], m.ui["open"]), (before, set()))

    def test_nothing_flickers(self):
        m, still = self.m, None
        m.rows[:] = [row("line %d" % i) for i in range(10)]
        for n in range(200):
            if n % 3 == 0:
                m.rows.append(row("more %d" % n))
            m.screen()
            self.assertEqual({line[-1] for line in m.grid[:-3]}, {(" ", "text", "base")})
            still = still or m.grid[-4:]
            self.assertEqual(m.grid[-4:], still)

    def test_drag_copies(self):
        self.m.rows[self.m.ui["top"] + 2:self.m.ui["top"] + 2] = [row("▄" * 40)]
        self.m.type(b"\x1b[<0;5;3M\x1b[<32;12;4M\x1b[<0;12;4m")
        self.assertNotIn("▄", self.m.copied[0])
        self.assertIn("line", self.m.copied[0])
        self.assertEqual(self.m.said, "Copied.")


    def test_copied_code_can_be_pasted(self):
        m = self.m
        code = lambda text: {"spans": [["  ", "answer"], ["│ ", "faint"], [text, "call"]], "bg": None, "act": None, "hot": None}
        m.rows[:] = [row("so:"), code("def f():"), code("    return 1"), code(""), code("f()")]
        m.screen()
        top = m.ui["chat_at"][1]
        for (y, x), (y2, x2), want in (((1, 0), (4, 20), "def f():\n    return 1\n\nf()"), ((2, 3), (2, 40), "return 1"), ((0, 0), (1, 40), "so:\ndef f():"),
                                       ((1, 8), (2, 40), "f():\n    return 1")):
            left = m.ui["chat_at"][0]
            m.type(b"\x1b[<0;%d;%dM\x1b[<32;%d;%dM\x1b[<0;%d;%dm" % (left + x + 1, top + y + 1, left + x2 + 1, top + y2 + 1, left + x2 + 1, top + y2 + 1))
            self.assertEqual(m.copied[-1], want)

    def test_only_messages_are_counted(self):
        self.m.scroll("by", -30)
        self.m.s["agent"]["items"] += [{"n": n, "kind": kind, "text": "x"} for n, kind in enumerate(("thought", "try", "done", "user", "text"), 2)]
        self.assertTrue(any("2 new messages " in line for line in self.show()))


@unittest.skipIf(os.name == "nt", "there it would really open them; test_windows has its own")
class Names(unittest.TestCase):
    """The name of a file under the mouse: its path is shown, a click opens it."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder, self.m, self.ran = os.path.realpath(folder.name), Fake(), []
        os.mkdir(self.folder + "/sub")
        for name in ("demo.html", "run.command", "sub/My song.m4a", "deep.txt", "x.txt"):
            pathlib.Path(self.folder, name).write_text("x")
        os.chmod(self.folder + "/x.txt", 0o755)
        os.symlink(self.folder + "/run.command", self.folder + "/trap.html")
        self.m.s["agent"].update(cwd=self.folder, items=[{"n": 1, "kind": "done", "files": [{"path": "sub/My song.m4a"}]}])
        space = self.m.s["live"]["link"]
        space.update(subprocess=types.SimpleNamespace(run=lambda c, **k: self.ran.append(c[4:]), DEVNULL=None), sys=types.SimpleNamespace(platform="darwin"),
                     shutil=types.SimpleNamespace(which=lambda name: name))
        clean = unittest.mock.patch.dict(os.environ)
        clean.start()
        self.addCleanup(clean.stop)
        for name in ("SSH_CONNECTION", "SSH_TTY"):
            os.environ.pop(name, None)

    def over(self, spans, column, act=None, kind="move"):
        self.m.rows = [{"spans": spans, "bg": None, "act": act}]
        self.m.ui["say"] = None
        self.m.screen()
        at = "%d;1" % (column + 1)
        return self.m.type((b"\x1b[<35;%sM" if kind == "move" else b"\x1b[<0;%s" + b"M\x1b[<0;%s" + b"m") % ((at.encode(),) * (1 if kind == "move" else 2)))

    def lines(self):
        return "".join(c[0] for c in self.m.grid[0] if "underline" in c[1])

    def test_hover(self):
        plain = self.over([["  I made demo.html. Done", "text"]], 4)
        self.assertNotIn("demo.html", plain[-1])
        self.assertEqual(self.lines(), "")
        self.assertIn("/demo.html", self.over([["  I made demo.html. Done", "text"]], 10, )[-1])
        self.assertEqual(self.lines(), "demo.html")
        self.assertIn("/sub/My song.m4a", self.m.link({"spans": [["日本 ", "text"], ["My song.m4a", "input"]]}, 8)[0])
        self.assertEqual(self.m.link({"spans": [["su…/My song.m4a", "input"]]}, 3)[0], self.folder + "/sub/My song.m4a")
        for text in ("gone.html", "https://a.b/demo.html", "sub", "demo…"):
            self.assertIsNone(self.m.link({"spans": [[text, "text"]]}, len(text) - 1), text)
        self.over([["  I made demo.html. Done", "text"]], 40)
        self.assertEqual(self.m.screen(), plain)

    def test_looked_up_once(self):
        with unittest.mock.patch("os.path.isfile", side_effect=os.path.isfile) as asked:
            self.over([["demo.html", "text"]], 2)
            count = asked.call_count
            self.m.screen(passes=5)
            self.assertEqual(asked.call_count, count)

    def test_click(self):
        done, acts = self.ran, []
        self.m.act = acts.append
        for name, what in (("demo.html", ["open", "demo.html"]), ("run.command", ["open", "-R", "run.command"]), ("trap.html", ["open", "-R", "run.command"]),
                           ("x.txt", ["open", "-R", "x.txt"])):
            done.clear()
            self.over([[name, "text"]], 2, ("open", ("file", 1)), "click")
            self.assertEqual(done, [[*what[:-1], self.folder + "/" + what[-1]]])
        self.m.type(b"\x1b[<0;3;1M\x1b[<0;3;1m")  # a double click opens once
        self.assertEqual((len(done), acts), (1, []))
        self.over([["demo.html", "text"], ["  +29", "add"]], 12, ("open", ("file", 1)), "click")
        self.over([["demo.html", "text"]], 2, ("open", ("out", 1)), "click")  # a call: its row opens as before
        self.assertEqual((len(done), len(acts)), (1, 2))

    def test_over_ssh_the_path_is_copied(self):
        os.environ["SSH_CONNECTION"] = "1"
        self.over([["demo.html", "text"]], 2, None, "click")
        self.assertEqual((self.ran, self.m.copied), ([], [self.folder + "/demo.html"]))
        self.assertIn("copied", self.m.said)


class Commands(unittest.TestCase):
    def test_resume_then_quit(self):
        m = Fake()
        m.type(b"/resume\r")
        self.assertEqual((m.text, m.kind), ("/resume ", "resume"))
        m.type(b"/quit\r")
        self.assertEqual((m.s.get("quit"), m.opened, m.text), (True, [], ""))

    def test_quit_from_everywhere(self):
        for before in (b"", b"/resume\r" + b"\x7f" * 8, b"/tools\r", b"/tools sh\r", b"/help\r", b"/model\r", b"/undo\r", b"/resume\rfix\x15",
                       b"\x0b\x15", b"/resume\r\x1b", b"\x0b\x1b", b"/mo\t", b"/tools\r\x1b[B\r\x1b", f"/{GONE}\r\x15".encode(), b"see @\x15", b"/\x1b", b"/model two\r"):
            m = Fake()
            m.type(before)
            m.type(b"/quit\r")
            self.assertTrue(m.s.get("quit"), before)

    def test_every_word_for_leaving(self):
        for typed in (b"exit\r", b"quit\r", b" quit \r", b"/exit\r", b"/exit()\r", b"/quit\r", b"/quit()\r", b"\x04", b"some words\x15\x04"):
            m = Fake()
            m.type(typed)
            self.assertEqual((m.s.get("quit"), m.sent, m.did, m.text), (True, [], [], ""), typed)
        for typed in (b"quit smoking: write a plan\r", b"how do I exit vim?\r", b"words\x04", b"words\x01\x04"):
            m = Fake()
            m.type(typed)
            self.assertFalse(m.s.get("quit"), typed)

    def test_the_first_screen_says_how_to_leave(self):
        m = Fake()
        self.assertIn("/quit to leave", "".join(m.screen()))
        m.touch({"kind": "user", "text": "x"})
        self.assertNotIn("/quit to leave", "".join(m.screen()))

    def test_complete_and_run(self):
        m = Fake()
        m.type(b"/re")
        self.assertEqual([x[0] for x in m.menu("entries")], ["/resume"])
        m.type(b"\t")
        self.assertEqual(m.text, "/resume ")
        m.type(b"\x15/mo\x1b[C\x1b[B\r")
        self.assertEqual((m.s["agent"]["model"], m.text, m.kind), ("two", "", None))
        m.type(b"/resume docs\r")
        m.type(b"/resume 1\r")
        self.assertEqual(m.opened, ["y", "x"])

    def test_unknown(self):
        m = Fake()
        m.type(f"/{GONE}\r".encode())
        self.assertEqual((m.text, m.sent), ("/" + GONE, []))
        self.assertIn(f"There is no {GONE}.", m.said)
        m.type(b"\x7f")
        self.assertEqual(m.said, "")
        m.type(b"\x15/resume zzz\r")
        self.assertEqual(m.text, "/resume zzz")
        self.assertIn("Nothing matches “zzz”", m.said)

    def test_a_path_that_is_there_is_a_message(self):
        m, there = Fake(), ("/usr/bin is a folder", "/etc/hosts", "/etc, what is it?", r"C:\Windows is a folder", r"\\server\share\a.txt")
        if os.name == "nt":
            there = (f"{TOP} is a folder", HERE, f"{TOP}, what is it?", *there[3:])
        with tempfile.TemporaryDirectory() as folder:
            pathlib.Path(folder, "my song.mp3").touch()
            for text in (*there, f"{folder}/my\\ song.mp3 what is this", f"'{folder}/my song.mp3'"):
                m.type(text.encode())
                self.assertFalse({c[1] for line in m.grid for c in line} & {"tool", "number", "string"}, text)  # it looks like a message
                m.type(b"\r")
                self.assertEqual((m.sent[-1], m.did), (text, []))
        m.type(b"/x/2\r")
        self.assertEqual(m.did, ["x/2"])
        m.s["user"]["space"]["tmp"] = 4
        m.type(b"/tmp\r")
        self.assertEqual(m.did, ["x/2", "tmp"])
        m.type(b"/\r")  # the row that is marked is completed, and nothing runs
        self.assertEqual((m.text, len(m.did), m.opened), ("/new", 2, []))

    def test_the_disk_is_asked_once_for_a_word(self):
        m, asked, there = Fake(), [], os.path.exists
        with unittest.mock.patch("os.path.exists", lambda path: asked.append(path) or there(path)):
            m.type(f"/{GONE} and".encode())
            asked.clear()
            m.type(b" more words")
            m.screen(passes=5)
        self.assertEqual(asked, [])

    def test_what_is_no_python_stays_with_a_word_about_it(self):
        m = Fake()
        for text, said in (("/new ideas for the parser", "/new takes nothing after it."), ("/qiut", "Did you mean /quit?"), ("/qiut()", "Did you mean /quit?"), (f"/{GONE} was not there", f"There is no {GONE}."),
                           ("/x = = 5", "Not Python yet: invalid syntax."), ("/copy", "There is no answer to copy yet."), ("/x = 1\ny = = 2", "in line 2.")):
            m.type(text.replace("\n", "\x1b[13;2u").encode() + b"\r")
            self.assertEqual((m.text, m.sent, m.did), (text, [], []))
            self.assertIn(said, m.said)
            m.type(b"\x03")
        for text, says in (("/usr/x is broken, why?", True), ("/fix the bug in main.py", True), ("/help me", True), ("/what can you do", True), ("/x = = 5", False), ("/clear", False), ("/tools", False)):
            m.type(text.encode() + b"\r")
            self.assertEqual("For a message, put a space in front." in m.said, says, (text, m.said))
            self.assertLessEqual(len(m.said), 72)
            m.type(b"\x15\x1b")
        m.type(b" /usr/x is broken\r")
        self.assertEqual(m.sent.pop(), " /usr/x is broken")
        self.assertEqual((m.opened, m.s.get("quit")), ([], None))
        m.type(b"/model that is faster please\r")
        self.assertEqual((m.text, m.s["agent"]["model"]), ("/model that is faster please", "one"))

    def test_another_chat_stops_the_work_first(self):
        for command, opened in ((b"/new\r", None), (b"/resume 1\r", "x")):
            m = Fake()
            agent = m.s["agent"]
            agent.update(busy=True, queue=["and then this"])
            m.stop = lambda who=agent, wait=0: who is agent and agent["busy"] and (m.sent.append("STOPPED"), agent.update(busy=False))
            m.type(command)
            self.assertEqual((m.sent, m.opened, m.text), (["STOPPED"], [opened], "and then this"))
            self.assertIn("was stopped", m.said)

    def test_esc_closes_the_list(self):
        m = Fake()
        m.type(b"/resu\x1b")
        self.assertEqual((m.text, m.kind), ("/resu", None))
        m.type(b"m")
        self.assertEqual(m.kind, "/")
        m.type(b"\x03/mo\x1b")
        m.type(b"\r")  # enter still means what the list would have offered
        self.assertEqual(m.text, "/model ")

    def test_a_closed_command_does_not_swallow_the_next_message(self):
        for typed in (b"/tools ", b"/resume shop", b"/undo"):
            m = Fake()
            m.type(typed + b"\x1b")
            self.assertEqual((m.text, m.kind), ("", None))
            m.type(b"thanks\r")
            self.assertEqual(m.sent, ["thanks"])

    def test_esc_gives_the_waiting_messages_back(self):
        m = Fake()
        m.s["agent"].update(busy=True, queue=["first", "second"])
        m.type(b"third")
        m.type(b"\x1b")
        self.assertEqual((m.sent, m.text, m.s["agent"]["queue"]), (["STOPPED"], "first\n\nsecond\n\nthird", []))

    def test_what_opens_below_the_screen_comes_into_view(self):
        m = Fake()
        m.rows = [row("line %d" % i, act=("open", i)) for i in range(40)]
        m.s["agent"]["items"] = [{"n": 1, "kind": "user", "text": "hi"}]
        m.screen()
        for rows in (6, 60):
            m.ui["marked"] = None
            m.act = lambda act: m.rows.extend(row("inside %d" % i) for i in range(rows))
            m.type(b"\x1b[Z\r")
            shown = "\n".join(m.screen())
            self.assertIn("line 39", shown)
            self.assertIn("inside 3", shown)
            del m.rows[40:]
            m.screen()

    def test_no_moving_light_without_color(self):
        m = Fake()
        with unittest.mock.patch.dict("os.environ", NO_COLOR="1"):
            m.s["agent"].update(busy=True)
            m.type(b"x")
            self.assertIsNone(m.ui["light"])
            g = m.draw("grid", 20, 1)
            m.draw("put", g, 0, 0, "running", "shimmer warn")
            self.assertEqual({c[1] for c in g[0][:7]}, {"shimmer warn"})

    def test_a_long_name_of_a_model_is_cut_in_its_middle(self):
        m = Fake()
        m.s["agent"]["model"] = "openrouter/anthropic/claude-sonnet-5"
        for w in (100, 60, 40, 30, 24):
            foot = m.screen(w, 12)[-1]
            self.assertRegex(foot, r"─ openr.*(net-5|t-5|-5) " if w < 60 else r"─ openrouter/anthropic/claude-sonnet-5 · /tmp ─")

    def test_a_name_alone_calls_it(self):
        m = Fake()
        m.type(b"/tools\r\r")
        self.assertEqual((m.kind, m.text, m.s["agent"]["items"][-1]["output"]), (None, "", "def sh():\n    pass"))
        m.s["user"]["space"].update(x=5, f=lambda: 1, g=lambda a, b=2: a)
        for text, did in ((b"/x", "x"), (b"/f", "f()"), (b"/x * 2", "x * 2"), (b"/y = f()", "y = f()"), (b"/ x", "x")):
            m.type(text + b"\r")
            self.assertEqual((m.did[-1], m.text), (did, ""))
        shown = m.type(b"/g\r")
        self.assertEqual((m.text, len(m.did)), ("/g(", 6))
        self.assertIn(" g(a, b=2) ", "\n".join(shown))

    def test_a_block(self):
        m = Fake()
        m.type(b"/for x in range(3):\r")
        self.assertEqual(m.text, "/for x in range(3):\n    ")
        m.type(b"if x:\rprint(x)\r\x7f\x7felse:\rpass\r")
        self.assertEqual((m.text, m.did), ("/for x in range(3):\n    if x:\n        print(x)\nelse:\n    pass\n", []))
        m.type(b"\r")
        self.assertEqual((m.text, m.did), ("", ["for x in range(3):\n    if x:\n        print(x)\nelse:\n    pass"]))
        m.type(b"\x1b[A")
        self.assertEqual(m.text.count("\n"), 5)
        m.type(b"\r")  # as it was: it runs at once
        self.assertEqual(len(m.did), 2)
        for text in (b"/x = [1,", b"/s = \'\'\'a", b"/x = 1 + \\"):
            m.type(text + b"\r")
            self.assertEqual((m.text[-1], len(m.did)), ("\n", 2))
            m.type(b"\x03")
        m.type(b"/x = 1\x1b[13;2ux\r")
        self.assertEqual(m.did[-1], "x = 1\nx")

    def test_pasted_python_stays_in_sight_and_does_not_run(self):
        m, code = Fake(), "def f(a):\n" + "    a += 1\n" * 12 + "    return a"
        m.type(b"/\x1b[200~" + code.encode() + b"\x1b[201~")
        self.assertEqual((m.text, m.did), ("/" + code, []))
        self.assertIn("keyword", {c[1] for c in m.grid[-2]})
        m.type(b"\r\r")
        self.assertEqual(m.did, [code])

    def test_the_colors_say_which_it_is(self):
        m = Fake()
        tones = lambda text: (m.type(b"\x03" + text), {c[1] for c in m.grid[-2] if c[0].strip(" │")})[1]
        self.assertEqual(tones(b"hello 5"), {"text"})
        self.assertEqual(tones(b"/quit"), {"tool"})
        self.assertEqual(tones(b"/x = 5"), {"tool", "text", "soft", "number"})

    def test_nothing_is_cut_off(self):
        m = Fake()
        about = "Serves a folder over the network so that a browser can read its files, and opens the page when it is ready"
        m.pieces = lambda: [{"name": "tool_with_a_long_name_%d" % i, "doc": about, "changed": False, "made_by_agent": True, "when": 0, "version": 1} for i in range(9)]
        for w in (60, 100):
            for text in (b"/", b"/tools ", b"/resume "):
                m.type(b"\x15" + text)
                for _ in range(12):
                    shown = "\n".join(m.screen(w, 30))
                    self.assertNotIn("…", shown)
                    line = next(line for line in m.grid if any(c[1].startswith("chosen") for c in line))
                    self.assertFalse([c for c in line if c[1] in ("hint", "soft") and c[0] not in " │"])
                    self.assertEqual({c[2] for c in line if c[1].startswith("chosen")}, {"band"})
                    m.type(b"\x1b[B")
        m.type(b"\x15/tools ")
        self.assertRegex("".join(m.screen(60, 30)), r"\d more")

    def test_the_whole_window(self):
        for w, h in ((40, 10), (60, 20), (125, 70), (240, 60)):
            m = Fake()
            m.rows = [dict(row("page"), bg="band")]
            m.s["agent"]["items"] = [{"n": 1, "kind": "text", "text": "page"}]
            lines = m.screen(w, h)
            self.assertEqual((lines[-1][0], lines[-1][-1], lines[-3][0], lines[-3][-1]), ("╰", "╯", "╭", "╮"))
            self.assertEqual({c[2] for c in m.grid[0]}, {"band"})

    def test_every_size(self):
        m = Fake()
        for text in (b"/", b"/resume ", b"/model ", b"/tools ", b"/undo ", b"/help\r", b"/tools sh\r", b"@"):
            m.type(b"\x15" + text)
            for size in ((80, 24), (30, 10), (20, 6), (200, 60)):
                m.screen(*size)

    def test_selfdraw(self):
        self.assertTrue(Fake().selfdraw())


class Question(unittest.TestCase):
    def ask(self, text="Read the cookies of your browser?", m=None, ago=5):
        m = m or Fake()
        m.s["agent"].update(busy=True, question={"text": text, "kind": "private"})
        m.screen()
        m.ui["ask"]["since"] -= ago
        m.ui["typed"] -= ago
        return m

    def test_answers(self):
        for data, want in ((b"y\r", True), (b"n\r", False), (b"\r", False), (b"\x1b[D\r", True), (b"\t\r", True), (b"\t\t\r", False), (b"yes\r", True),
                           (b"no\r", False), (b"YES\r", True)):
            m = self.ask()
            self.assertIn("Read the cookies of your browser?", "\n".join(m.screen()))
            for i in range(len(data)) if data.isalpha() else [0]:
                m.type(data[i:i + 1] if data.isalpha() else data)
            self.assertEqual((m.answers, m.text, m.sent), ([want], "", []), data)

    def test_choices_and_own_words(self):
        for data, want in ((b"2\r", "blue"), (b"\r", "red"), (b"2 reds\r", "2 reds"), (b"\t\r", "blue"), (b"\x1b[B\x1b[B\r", "a green one"), (b"\x1b[A\r", "a green one"),
                           (b"dark red\r", "dark red"), (b"y\r", "y")):
            m = Fake()
            m.s["agent"].update(busy=True, question={"text": "Which color?", "kind": "", "choices": ["red", "blue", "a green one"]})
            for w, h in ((80, 24), (30, 8), (80, 24)):
                self.assertIn("3 a green one", "\n".join(m.screen(w, h)))
            m.ui["ask"]["since"] -= 5
            m.ui["typed"] -= 5
            for event in m.keys(data, True)[0]:
                m.frame("event", event)
            self.assertEqual((m.answers, m.text, m.sent), ([want], "", []), data)
        m = Fake()
        m.s["agent"].update(busy=True, question={"text": "Which name?", "kind": "", "choices": []})
        m.screen()
        m.ui["ask"]["since"] -= 5
        m.type(b"\r\t\x1b[B")
        self.assertEqual(m.answers, [])
        path = f"{TOP} a b.txt" if os.name == "nt" else "/tmp a b.txt"  # a path that is there
        m.type(path.encode() + b"\r")
        self.assertEqual((m.answers, m.text, m.sent), ([path], "", []))

    def test_how_long_a_yes_counts(self):
        m, kept = Fake(), {"models": {"one": {}}}
        m.config = lambda new=None: kept.update(new or {}) or kept
        guard = types.SimpleNamespace(UNTIL={"message": "until your next message", "once": "for one step only"}, until=lambda: "message")
        piece, m.piece = m.piece, lambda name: guard if name == "guard" else piece(name)
        self.assertIn(", in use", "\n".join(m.type(b"/yes ")))
        m.type(b"once\r")
        self.assertEqual((kept["yes"], m.s["agent"]["items"][-1]["output"]), ("once", "Your yes now counts for one step only."))

    def test_click_on_a_choice(self):
        m = Fake()
        m.s["agent"].update(busy=True, question={"text": "Which color?", "kind": "", "choices": ["red", "blue"]})
        y = next(i for i, line in enumerate(m.screen()) if "2 blue" in line)
        m.ui["ask"]["since"] -= 5
        m.type(b"\x1b[<0;%d;%dM\x1b[<0;%d;%dm" % (9, y + 1, 9, y + 1))
        self.assertEqual(m.answers, ["blue"])

    def test_a_sentence_is_no_answer(self):
        for text in ("you can tell me first", "no idea, what is it?", "y", "n"):
            m = self.ask()
            for letter in text.encode():
                m.type(bytes([letter]))
            self.assertEqual((m.answers, m.text), ([], text))
        m = self.ask()
        m.type(b"you can tell me first\r")
        self.assertEqual((m.answers, m.sent), ([], ["you can tell me first"]))

    def test_click(self):
        m = self.ask()
        y = next(i for i, line in enumerate(m.screen()) if "n no" in line)
        x = m.screen()[y].index("n no")
        m.type(b"\x1b[<0;%d;%dM\x1b[<0;%d;%dm" % (x + 1, y + 1, x + 1, y + 1))
        self.assertEqual(m.answers, [False])

    def test_never_from_someone_who_is_typing(self):
        m = Fake()
        m.type(b"also check ")
        self.ask("Delete the build folder?", m)  # after a long pause
        for letter in b"your notes":
            m.type(bytes([letter]))
        self.assertEqual((m.text, m.answers), ("also check your notes", []))
        m.type(b"\r")
        self.assertEqual((m.sent, m.answers), (["also check your notes"], []))
        m.type(b"y")  # enter was pressed just now
        self.assertEqual((m.text, m.answers), ("y", []))
        m.type(b"\r")
        self.assertEqual((m.text, m.answers), ("", [True]))

    def test_never_before_it_can_be_noticed(self):
        m = self.ask(ago=0)
        m.ui["typed"] -= 5
        m.type(b"y")
        self.assertEqual((m.text, m.answers), ("y", []))

    def test_choosing_with_text_in_the_box(self):
        m = Fake()
        m.type(b"half a thought")
        self.ask(m=m)
        self.assertIn("<Tab> to choose, then <CR>", "\n".join(m.screen()))
        m.type(b"\t\r")
        self.assertEqual((m.answers, m.text, m.sent), ([True], "half a thought", []))
        m = self.ask()
        m.type(b"\tx\r")  # typing takes the choice back
        self.assertEqual((m.answers, m.sent), ([], ["x"]))

    def test_a_long_question_is_read_first(self):
        text = " ".join("word%d" % i for i in range(300)) + " END"
        m = self.ask(text)
        m.type(b"y\r")
        self.assertEqual(m.answers, [])
        self.assertIn("<PageDown> to read on", m.said)
        self.assertRegex("\n".join(m.screen()), r"\d+ more lines · <PageDown>")
        m.type(b"\t\r")
        self.assertEqual(m.answers, [])
        for _ in range(9):
            m.type(b"\x1b[6~")
        self.assertIn("END", "\n".join(m.screen()))
        m.type(b"\r")
        self.assertEqual(m.answers, [True])
        m = self.ask("A question that needs two rows on a very small screen, really")
        for size in ((40, 7), (24, 6), (20, 5)):
            grid, _ = m.frame("draw", *size)
            if "screen, really" not in " ".join("".join(c[0] for c in line).strip(" │") for line in grid):
                self.assertFalse(m.ui["ask"]["whole"], size)
        m = self.ask(text)
        m.type(b"n\r")
        self.assertEqual(m.answers, [False])

    def test_nothing_hides_it(self):
        for before in (b"/help\r", b"/tools sh\r", b"/", b"see @", b"/resume "):
            m = Fake()
            m.type(before)
            self.ask(m=m)
            self.assertIn("Read the cookies of your browser?", "\n".join(m.screen()), before)
            if before.endswith(b"\r"):
                m.type(b"n\r")
                self.assertEqual(m.answers, [False])

    def test_commands_still_work(self):
        m = self.ask()
        m.type(b"/quit\r")
        self.assertTrue(m.s["quit"])


class Box(unittest.TestCase):
    def test_only_text_inside(self):
        m = Fake()
        lines = m.type(b"hello")
        self.assertEqual(lines[-2].strip(" │"), "hello")
        self.assertTrue(lines[-1].startswith("╰─ one · /tmp ─"), lines[-1])
        self.assertEqual({c[2] for line in m.grid for c in line}, {"base"})

    def test_the_list_belongs_to_the_box(self):
        m = Fake()
        edge = "".join(line.strip()[0] for line in m.type(b"/")[-13:])
        self.assertEqual(edge, "╭│││││││││├│╰")

    def test_running_programs(self):
        m = Fake()
        m.s["agent"]["items"] = [{"n": 1, "kind": "done", "running": ["node"]}]
        self.assertTrue(any("node still running · /stop ends it" in line for line in m.screen()))
        m.type(b"/stop\r")
        self.assertEqual(m.sent, ["ENDED"])
        m.ui["say"] = None
        self.assertFalse(any("still running" in line for line in m.screen()))

    def test_the_light(self):
        m, clock = Fake(), [100.0]
        real, m.frame.__globals__["time"] = time, type("Time", (), {"monotonic": staticmethod(lambda: clock[0])})

        def lit(seconds):
            clock[0] += seconds
            m.screen()
            return {(x, y): int(c[1][4]) for y, line in enumerate(m.grid) for x, c in enumerate(line) if c[1].startswith("glow")}
        try:
            m.s["agent"]["busy"] = True
            lit(0)
            self.assertNotIn(1, lit(0.1).values())  # a soft start
            places = set()
            for _ in range(100):
                places |= set(lit(0.04))
            self.assertEqual(len(places), 2 * 80 + 2)  # all four sides
            m.s["agent"]["busy"] = False
            shine = [sum(5 - n for n in lit(0.1).values()) for _ in range(20)]
            self.assertGreater(shine[5], 0)
            self.assertEqual(shine[-1], 0)
        finally:
            m.frame.__globals__["time"] = real


if __name__ == "__main__":
    unittest.main()
