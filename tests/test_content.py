"""The conversation view: nothing jumps, closing undoes opening, and no ending is lost."""
import copy
import json
import os
import threading
import time
import types
import unittest

PIECES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "monolith", "pieces")


class Pieces:
    def __init__(self, items=()):
        self.s = {"agent": {"items": list(items)}, "ui": {"open": set(), "tick": 0, "hover": None}}
        self.loaded = {}

    def piece(self, name):
        if name not in self.loaded:
            path = os.path.join(PIECES, name + ".py")
            if not os.path.exists(path):
                raise AttributeError(name)
            self.loaded[name] = module = types.ModuleType(name)
            module.m = self
            with open(path) as f:
                exec(compile(f.read(), path, "exec"), module.__dict__)
        return self.loaded[name]

    def __getattr__(self, name):
        return getattr(self.piece(name), name)


def attempt(n, tool, note, result, ok=True, made=True, event="used", version=1, **more):
    return {"n": n, "kind": "try", "tool": tool, "made": made, "event": event, "version": version, "call": f'{tool}("a {n}")', "note": note,
            "code": f"def {tool}(query, wait=(1, 2)):\n    return query", "change": None, "ok": ok, "running": False, "started": time.monotonic(),
            "seconds": 1, "result": result, "output": "\n".join(f"line {i}" for i in range(40)), "latest": "", "calls": [], **more}


def story():
    out = [{"kind": "user", "text": "download my favorite song"}, {"kind": "thought", "text": "hm", "done": True, "seconds": 1}]
    for i in range(5):
        out.append(attempt(0, "python", f"look at part {i}", f"found part {i}", made=False, event="ran", calls=[{"call": f'sh("ls {i}")', "result": "", "ok": True, "output": f"file {i}", "diff": None}]))
    out.append({"kind": "text", "text": "I will write a tool for this.", "done": True})
    for i in range(12):
        out.append({"kind": "thought", "text": "hm", "done": True, "seconds": 1})
        change = [[1, "-", "x = 'one'"], [1, "+", "x = 'two'"]] if i else None
        out.append(attempt(0, "download_song", f"way {i} with a rather long note about it", f"the site refused it for reason number {i}, which is long enough to wrap", i == 11, event="improved" if i else "made", version=i + 1, change=change))
    out.append({"kind": "text", "text": "Saved.\n\n| a | b |\n|---|---|\n| x | 1 |\n\n```python\n" + "x = 1\n" * 20 + "```", "done": True})
    out.append({"kind": "done", "seconds": 9, "stopped": False, "running": ["server"], "files": [{"path": "a.py", "add": 1, "del": 1, "rows": [[1, "-", "a"], [1, "+", "b"]]}]})
    out += [{"kind": "user", "text": "again"}, attempt(0, "download_song", "", "saved"), {"kind": "notice", "text": "The model did not answer.", "error": True}]
    for n, it in enumerate(out):
        it["n"] = n
    return out


def shape_of(value):
    return Pieces().shape(value)


def flat(rows):
    return ["".join(s[0] for s in r["spans"]) for r in rows]


def moments(items):
    """Every state a turn goes through while it runs."""
    for i, it in enumerate(items):
        before = items[:i]
        if it["kind"] == "thought":
            yield before + [{**it, "done": False}]
        elif it["kind"] == "try":
            yield before + [{**it, "running": True, "ok": None, "result": "", "output": "", "latest": "40%"}]
        elif it["kind"] == "text":
            for end in range(1, len(it["text"]), 9):
                yield before + [{**it, "text": it["text"][:end], "done": False}]
        yield before + [it]


def numbered(items):
    for n, it in enumerate(items):
        it.setdefault("n", n)
    return items


def spawned(n, task, items, **more):
    call = {"call": f'spawn("{task}")', "name": "spawn", "ok": True, "result": "", "output": "", "running": more.get("running", False),
            "started": time.monotonic(), "seconds": 3, "agents": [{"task": task, "items": items}]}
    return attempt(n, "python", "x", "", made=False, event="ran", output="", calls=[call], **{"code": f'spawn("{task}")', **more})


def ran(n, code, output="", ok=True, result="done", **more):
    call = {"call": code, "name": code.split("(")[0], "ok": ok, "result": result, "output": output, "diff": None}
    return {**attempt(n, "python", "a note in words", result, ok, made=False, event="ran", output=output, calls=[call]), "code": code, "call": code, **more}


DONE = {"kind": "done", "seconds": 9, "stopped": False, "running": [], "files": []}


class Content(unittest.TestCase):
    def chat(self, *items, **agent):
        m = Pieces(numbered(list(items)))
        m.s["agent"].update(agent)
        return m

    def texts(self, m, width=72):
        return [x.rstrip() for x in flat(m.transcript(width))]

    def test_a_call_and_what_came_out(self):
        m = self.chat(ran(0, 'sh("ls")', "", seconds=0.4, memory=860_000_000), ran(1, 'print(read("a.txt"))', "a\nb\nc", seconds=23))
        self.assertEqual(self.texts(m), ['  sh("ls")  860 MB', "  └ None", "", '  read("a.txt")  23.0s', "  └ 3 lines"])
        self.assertEqual({r["bg"] for r in m.transcript(72)}, {None})

    def test_mentions_are_data(self):
        m = Pieces()
        for it, want in ((ran(1, "f()", "/tmp/x/song.m4a"), "song.m4a"), (ran(1, "f()", "", True, "{'bpm': 128}"), "{'bpm': 128}"), (ran(1, "f()", "{'bpm': 128, 'key': 'A'}"), "2 items"),
                         (ran(1, "f()", "a long sentence that explains it"), "a long sentence that explains it"), (ran(1, "f()", "", True, "done"), ""), (ran(1, "f()", "a\nb\n... 900 characters left out ...\nc\nd", lines=3000), "3000 lines, the middle was left out"),
                         (ran(1, "f()", "a\n\nb\n"), "3 lines"),
                         (ran(1, "f()", "Traceback (most recent call last):\n  File\nRuntimeError: it is broken", False, "it is broken"), "failed: it is broken"),
                         (ran(1, "f()", "urllib.error.HTTPError: HTTP Error 403: Forbidden", False, "HTTP Error 403: Forbidden"), "failed: HTTP Error 403: Forbidden"),
                         (ran(1, 'sh("x")', "", False, "exit 1"), "failed: exit 1"),
                         (ran(1, 'sh("ls -la")', "total 8\ndrwxr-xr-x 3 a b 96 Dec 25 11:28 .\ndrwxr-xr-x 3 a b 96 Dec 25 11:28 ..\n-rw-r--r-- 1 a b 9 Dec 25 11:27 a.txt"), "4 lines"),
                         (ran(1, 'sh("pip install -q numpy scipy")', "ok"), "ok")):
            self.assertEqual(m.mention(it)[0], want)

    def test_a_script_says_what_it_does(self):
        """Scripts as models write them: one call that does the work is shown, anything else is python() with the model's note."""
        m = Pieces()
        shown = lambda code, note="a note", **more: m.piece("entry").written({**ran(1, "x"), "code": code, "note": note, "calls": [], **more})
        for code, note, want in (
                ("import os\nd='/w/slowwater'\nfor f in sorted(os.listdir(d)):\n    p=os.path.join(d,f)\n    print(f, os.path.getsize(p))", "verify the 5 mp3 files are real", None),
                ("try:\n    import openpyxl; print('have openpyxl', openpyxl.__version__)\nexcept ImportError as e:\n    print('no openpyxl:', e)", "check if openpyxl already present", None),
                ("d='/w/car.log'\nlines=open(d).read().splitlines()\nprint(len(lines))\nfor l in lines[:40]: print(l)", "inspect car.log format", None),
                ('rows=[("48.90","EUR"),("126.00","EUR")]\ntotal=sum(float(a.replace(",",".")) * 0.92 for a,c in rows)\nprint(total)', "Compute total in EUR", None),
                ("print(a)\nprint('-----')\nprint(b)", "see what spawn returned", None), ("def broken(", "try it", None), ("1/0", "divide", None),
                ("r = subprocess.run(['yt-get','--flat','https://tube.example/x'], capture_output=True)\nprint(r.returncode, r.stdout)", "list playlist entries",
                 "subprocess.run(['yt-get','--flat','https://tube.example/x'], capture_output=True)"),
                ("import time\ntime.sleep(60)\nprint('done')", "sleep 60 seconds", "time.sleep(60)"), ('print(sh("ls"))', "look", 'sh("ls")')):
            self.assertEqual(shown(code, note), want or f'python("{note}")')
        self.assertEqual(shown("1/0", ""), "python()")
        self.assertEqual(shown("print(sh('cat ' + d))", calls=[{"name": "sh", "call": 'sh("cat /w/car.log")', "ok": True}]), 'sh("cat /w/car.log")')

    def test_a_script_around_two_children_is_its_own_row(self):
        code = 'd = "/w"\na = spawn("Read " + d + "/expenses.csv")\nb = spawn("Read " + d + "/car.log")\nra, rb = a.result(), b.result()'
        kids = [{"call": f'spawn("Read /w/{name}")', "name": "spawn", "ok": True, "result": "x", "output": "x", "agents": [{"task": f"Read /w/{name}", "items": numbered(items)}]}
                for name, items in (("expenses.csv", [ran(0, 'read("/w/expenses.csv")', "a\nb"), {"kind": "text", "text": "731.14", "done": True}, dict(DONE)]),
                                    ("car.log", [{"kind": "text", "text": "15", "done": True}, dict(DONE)]))]
        m = self.chat({**ran(0, "x", "Traceback (most recent call last):\nAttributeError: 'str' object has no attribute 'result'", False, "'str' object has no attribute 'result'", seconds=13.2),
                       "code": code, "note": "spawn two child agents in parallel", "calls": kids})
        self.assertEqual(self.texts(m), ['  python("spawn two child agents in parallel")  13.2s', '  │ spawn("Read /w/expenses.csv")  9.0s', '  │ │ read("/w/expenses.csv")  1.0s', "  │ │ └ 2 lines",
                                         "  │ └ 731.14", '  │ spawn("Read /w/car.log")  9.0s', "  │ └ 15", "  └ failed: 'str' object has no attribute 'result'"])
        m.act(m.transcript(72)[0]["act"])
        self.assertIn("a.result()", "\n".join(self.texts(m)))
        m.act(next(r["act"] for r in m.transcript(72) if r["act"] and r["act"][0] == "enter"))
        self.assertEqual(self.texts(m)[0], '  spawn("Read /w/expenses.csv")')

    def test_a_script_that_failed_after_its_only_call(self):
        call = {"call": 'spawn("count")', "name": "spawn", "ok": True, "result": "x", "output": "x", "agents": [{"task": "count", "items": numbered([dict(DONE)])}]}
        m = self.chat({**ran(0, "x", "AttributeError: no", False, "no"), "code": 'a = spawn("count")\nprint(a.result)', "note": "count it", "calls": [call]})
        self.assertEqual(self.texts(m)[:2], ['  python("count it")  1.0s', '  │ spawn("count")  9.0s'])

    def test_values_are_read_as_python(self):
        m = Pieces()
        names = ["Moss Garden", "Paper Lanterns", "Night Ferry", "Cedar", "Slow Water"]
        for value, want in (([f"/w/drive/slowwater/{n}.mp3" for n in names], "5 items"), (["/w/Slow Water.mp3"], "1 item"), ([], "0 items"), (["Done.\nTwo files.", "Done.\nTwo files."], "2 items"), (list(range(40)), "40 items"),
                            ({str(i): "x" * 9 for i in range(9)}, "9 items")):
            self.assertEqual(m.mention(ran(1, "f()", repr(value)))[0], want)
        self.assertEqual(m.mention(ran(1, "f()", "['/w/a.mp3', '/w/Slow Water.mp3"))[0], "['/w/a.mp3', '/w/Slow Water.mp3")

    def test_failures_say_the_real_reason(self):
        m = Pieces()
        for output, result, want in (
                ("ERROR: [tube] sw01: Sign in to confirm you're not a bot. Use --cookies", "Sign in to confirm you're not a bot", "failed: Sign in to confirm you're not a bot"),
                ("PermissionError: [Errno 1] Operation not permitted: '/tmp/raw'", "Operation not permitted: '/tmp/raw'", "failed: Operation not permitted: '/tmp/raw'"),
                ("The user did not allow this: install software.", "not allowed: install software", "not allowed: install software"),
                ("ERROR: [tube] aB3dE5fG7hJ: The page needs to be reloaded.", "The page needs to be reloaded", "failed: The page needs to be reloaded"),
                ("AttributeError: 'str' object has no attribute 'result'", "'str' object has no attribute 'result'", "failed: 'str' object has no attribute 'result'"),
                ("IsADirectoryError: [Errno 21] Is a directory: '/w'", "Is a directory: '/w'", "failed: Is a directory: '/w'"), ("", "", "failed: it gave no reason"),
                ("\nStopped by the user, and left behind because it did not end.", "", "stopped")):
            words, tone = m.mention(ran(1, "f()", output, False, result))
            self.assertEqual((words, tone), (want, "error bold" if want.startswith("failed") else "soft"))
        long = "the reason goes on to the end of the row, " * 5
        self.assertGreater(len(self.texts(self.chat(ran(1, "f()", "", False, long)), 100)[1]), 90)

    def test_a_new_tool_opens_to_its_source(self):
        m = self.chat(attempt(0, "fetch", "new", "version 1", event="made"))
        m.act(m.transcript(72)[1]["act"])
        self.assertIn("    def fetch(query, wait=(1, 2)):", self.texts(m))

    def test_a_question_is_waited_for(self):
        m = self.chat(ran(1, 'sh("pip install x")', "", None, "", running=True), busy=True, question={"text": "Install?", "kind": "x", "by": 1})
        self.assertEqual(self.texts(m)[:2], ['  sh("pip install x")', "  └ waiting for you"])
        self.assertEqual(m.transcript(72)[1]["spans"][-1][1], "warn")
        m.s["agent"]["question"]["by"] = 7
        self.assertIn("running", self.texts(m)[1])
        m.s["agent"]["question"] = None
        self.assertIn("running", self.texts(m)[1])

    def test_a_made_tool_is_a_call_without_version(self):
        change = [[1, "+", "a"], [2, "+", "b"], [3, "-", "c"]]
        m = self.chat(attempt(0, "fetch", "new", "version 1", event="made"), attempt(1, "fetch", "better", "version 4", event="improved", version=4, change=change))
        self.assertEqual(self.texts(m), ['  make("fetch")  1.0s', "  └ 2 lines", "", '  make("fetch")  1.0s', "  └ +2 -1"])

    def test_a_tool_that_is_kept_already(self):
        m = self.chat(attempt(0, "fetch", "again", "version 2", event="improved", version=2, same=True))
        self.assertEqual(self.texts(m), ['  make("fetch")  1.0s', "  └ unchanged"])

    def test_many_files_are_one_row(self):
        move = lambda i: {"path": f"in/2024-{i}.txt", "from": f"in/scan_{i}.txt", "word": "renamed", "add": 0, "del": 0, "rows": []}
        change = lambda i, **more: {"path": f"a{i}.py", "add": 2, "del": 1, "rows": [[1, "+", "new"]], **more}
        m = Pieces([{**DONE, "n": 1, "files": [*map(move, range(12)), change(0, word="deleted"), *map(change, range(1, 8))]}])
        self.assertEqual(self.texts(m), ["  7 files changed  +14  -7", "  12 files renamed", "  a0.py  deleted  +2  -1"])
        for word in ("", "renamed"):
            m.act(next(r["act"] for r in m.transcript(72) if (word or "changed") in "".join(s[0] for s in r["spans"])))
        said = self.texts(m)
        self.assertEqual((said[1], said[9]), ("    a1.py  +2  -1", "    in/scan_0.txt to 2024-0.txt"))
        m.act(m.transcript(72)[1]["act"])
        self.assertIn("+ new", self.texts(m)[2])
        self.assertEqual(self.texts(Pieces([{**DONE, "n": 1, "files": [move(3)]}])), ["  in/scan_3.txt to 2024-3.txt  renamed"])

    def test_the_name_of_a_changed_file_stays_visible(self):
        far = "/private/tmp/some/very/long/folder that has spaces in its name/and another long one/letters/"
        file = lambda name, **more: {"path": far + name, "add": 2, "del": 1, "rows": [[1, "+", "x"]], **more}
        name, late = "2025-06-23 Waterworks.txt", {"add": 0, "del": 0, "rows": [], "word": "renamed"}
        for width in (60, 72, 100, 200):
            for one, seen in [(file(name), [name, "+2"]), (file(name, word="deleted"), [name, "deleted"]), (file(name, **{**late, "from": far + "scan_4261.txt"}), [name, "scan_4261.txt to ", "renamed"]),
                              (file(name, **{**late, "from": "/private/tmp/other/long/folder/with/many/parts/in/it/scan_4261.txt"}), [name, "scan_4261.txt to "])]:
                rows = Pieces([{**DONE, "n": 1, "files": [one]}]).transcript(width)
                text = "".join(s[0] for s in rows[0]["spans"])
                self.assertLessEqual(len(text), width)
                for part in seen:
                    self.assertIn(part, text, width)

    def test_a_cut_path_keeps_its_end(self):
        far = [f"/private/tmp/one/very/long/way/to/some folder/that/nobody/can/see/all/of/{name}" for name in ("garden (1).md", "salary (1).csv")]
        for value, output in ((far, repr(far)), (None, "\n".join(far))):
            m = self.chat({**ran(0, "f()", output), "event": "used", "shape": Pieces().shape(value)})
            for width in (60, 72):
                said = self.texts(m, width)
                self.assertTrue(said[1].endswith("/garden (1).md") and said[2].endswith("/salary (1).csv"), said)

    def test_numbers_without_noise_on_the_screen_only(self):
        one = ran(0, "f()", "total: -8550.219999999998\nshare 0.3333333333333333 of 1234.5678901234 at 47.123456", memory=3_000_000)
        m = self.chat(one, ran(1, "g()", "17663.309999999998"))
        self.assertEqual(self.texts(m)[:2] + self.texts(m)[-1:], ["  f()  1.0s", "  └ 2 lines", "  └ 17663.31"])
        m.act(m.transcript(72)[1]["act"])
        self.assertEqual(self.texts(m)[2:4], ["    total: -8550.22", "    share 0.3333 of 1234.5679 at 47.123456"])
        self.assertIn("-8550.219999999998", one["output"])
        rows = Pieces().piece("shape").columns([["Groceries", "-8550.219999999998"], ["Rent", "-1234.5"]], 60)
        self.assertEqual(["".join(s[0] for s in r) for r in rows], ["Groceries  -8550.22", "Rent        -1234.5"])

    def test_held_back_runs_and_notes_do_not_show(self):
        m = self.chat(ran(0, 'sh("ls")', "a"), ran(1, 'sh("x")', "", False, "a third variant of the same command, not run"))
        self.assertEqual(len(m.transcript(72)), 2)
        self.assertNotIn("note", "".join(self.texts(m)))

    def test_opening_shows_the_output_under_the_mention(self):
        m = self.chat(ran(0, "f()", "\n".join(f"line {i}" for i in range(40))), {"kind": "text", "text": "end", "done": True})
        was = copy.deepcopy(m.transcript(72))
        m.act(was[1]["act"])
        rows = m.transcript(72)
        self.assertEqual(self.texts(m)[1:3], ["  └ 40 lines", "    line 0"])
        self.assertIn("    line 39", self.texts(m))
        self.assertEqual([r["bg"] for r in rows[1:43]], [None] + ["opened"] * 40 + [None])
        m.act(m.transcript(72)[5]["act"])
        self.assertEqual(m.transcript(72), was)
        self.assertEqual(m.s["ui"]["open"], set())

    def test_open_and_close_restore(self):
        for width in (30, 72, 100):
            m = Pieces(story() + [spawned(900, "look", story())])
            for act in [r["act"] for r in m.transcript(width) if r["act"] and r["act"][0] == "open"]:
                was = copy.deepcopy(m.transcript(width))
                m.act(act)
                self.assertNotEqual(was, m.transcript(width), act)
                m.act(act)
                self.assertEqual(was, m.transcript(width), act)

    def test_calls_of_a_child_stand_between_its_call_and_its_result(self):
        inner = numbered([{"kind": "user", "text": "count"}, ran(1, 'read("a")', "a\nb"), spawned(2, "deeper", numbered([ran(0, 'sh("ls")', "x"), dict(DONE)])),
                          {"kind": "text", "text": "2 lines", "done": True}, dict(DONE)])
        m = self.chat(spawned(0, "count", inner))
        self.assertEqual(self.texts(m), ['  spawn("count")  9.0s', '  │ read("a")  1.0s', "  │ └ 2 lines", '  │ spawn("deeper")  9.0s', '  │ │ sh("ls")  1.0s',
                                         "  │ │ └ x", "  │ └ None", "  └ 2 lines"])

    def test_a_child_with_many_calls_shows_the_last_three(self):
        inner = [ran(i, f'read("{i}")', "a\nb") for i in range(9)]
        m = self.chat(spawned(0, "count", inner, running=True), busy=True)
        self.assertEqual(self.texts(m)[1:3], ["  │ 6 calls  read  6.0s", "  │ read"])
        self.assertEqual(len(m.transcript(72)), 1 + 1 + 1 + 3 + 1)
        m.act(m.transcript(72)[1]["act"])
        self.assertEqual(len(m.transcript(72)), 1 + 1 + 1 + 9 + 1)

    def test_going_into_a_child_and_back(self):
        deep = numbered([ran(0, 'sh("ls")', "x"), dict(DONE)])
        inner = numbered([{"kind": "user", "text": "count"}, ran(1, 'read("a")', "a\nb"), spawned(2, "deeper", deep), dict(DONE)])
        m = self.chat({"kind": "user", "text": "go"}, spawned(1, "count", inner))
        m.s["ui"].update(top=7, follow=False, seen=2)
        was = copy.deepcopy(m.transcript(72))
        m.act(was[2]["act"])
        self.assertEqual(self.texts(m)[:3], ['  spawn("count")', "", '  read("a")  1.0s'])
        m.act(next(r["act"] for r in m.transcript(72)[1:] if r["act"] and r["act"][0] == "enter"))
        self.assertEqual(self.texts(m)[:3], ['  spawn("deeper")', "", '  sh("ls")  1.0s'])
        m.act(("up",))
        self.assertEqual(self.texts(m)[0], '  spawn("count")')
        m.act(m.transcript(72)[0]["act"])
        self.assertEqual((m.transcript(72), m.s["ui"]["top"], m.s["ui"]["follow"]), (was, 7, False))
        self.assertEqual(m.s["ui"]["seen"], 2)
        self.assertFalse(m.act(("up",)))

    def test_a_grandchild_opens_in_one_step(self):
        inner = numbered([spawned(0, "deeper", numbered([ran(0, 'sh("ls")', "x")]))])
        m = self.chat(spawned(0, "count", inner))
        m.act(m.transcript(72)[1]["act"])
        self.assertEqual(self.texts(m)[:3], ['  spawn("deeper")', "", '  sh("ls")  1.0s'])
        m.act(("up",))
        self.assertEqual(self.texts(m)[0], '  spawn("count")  3.0s')

    def test_many_calls_fold_when_the_turn_ends(self):
        calls = [ran(i, f'read("{i}")', "a\nb") for i in range(30)]
        m = self.chat({"kind": "user", "text": "go", "n": 100}, *calls, busy=True)
        self.assertNotIn("calls", "".join(self.texts(m)))
        m.s["agent"]["busy"] = False
        self.assertEqual(self.texts(m)[2:5], ["  25 calls  read  25.0s", "  read", '  │ "25"  2 lines  1.0s'])
        self.assertEqual(len([x for x in self.texts(m) if x]), 1 + 1 + 1 + 5)
        m.act(m.transcript(72)[2]["act"])
        self.assertEqual(len([x for x in self.texts(m) if x]), 1 + 1 + 1 + 30)

    def test_nothing_above_moves_while_it_works(self):
        for width in (60, 100):
            m, last, fixed = Pieces(), [], 0
            m.s["agent"]["busy"] = True
            for items in moments(story()[:33]):  # one turn; when it is over its earlier calls fold
                m.s["agent"]["items"] = items
                rows = copy.deepcopy(m.transcript(width))
                self.assertEqual(rows[:fixed], last[:fixed])
                before = Pieces(items[:-1])
                before.s["agent"]["busy"] = True
                newest = max((i for i, x in enumerate(items) if x["kind"] == "try"), default=0)
                before = Pieces(items[:newest])  # the window of the newest folds when something follows it
                last, fixed = rows, len(before.transcript(width))

    def test_stopping_is_not_a_failure(self):
        m = self.chat({"kind": "user", "text": "go"}, ran(1, 'sh("sleep 9")', "41%", False, "41%"), {**DONE, "stopped": True})
        self.assertIn("  └ stopped", self.texts(m))
        self.assertFalse([s for r in m.transcript(72) for s in r["spans"] if s[1] == "error"])

    def test_a_running_child_counts(self):
        m = self.chat(spawned(0, "count", [], running=True, ok=None), busy=True)
        m.s["agent"]["items"][0]["calls"][0].pop("started")
        self.assertEqual(self.texts(m)[-1], "  └ running")
        self.assertRegex(self.texts(m)[0], r'^  spawn\("count"\)$')

    def test_joints_carry_the_state(self):
        joints = lambda m: ["".join(s[1] for s in r["spans"] if s[0] in ("└ ", "│ ")) for r in m.transcript(72)]
        good, bad, live = ran(0, "f()", "x"), ran(1, "f()", "ValueError: no", False, "no"), ran(2, "f()", "", None, "", running=True)
        for it, want in ((good, "border"), (bad, "error"), (live, "warn")):
            m = self.chat(dict(it), busy=True)
            self.assertEqual(joints(m), ["", want])
            before = self.texts(m)
        m.s["agent"]["items"][0].update(running=False, ok=True, result="done")  # it ends: only words and colors change
        self.assertEqual(len(before), len(self.texts(m)))
        self.assertTrue(joints(m)[1].startswith("mix:warn:border:"))
        m.s["ui"]["windows"][2, -1]["ended"] -= 1
        self.assertEqual(joints(m), ["", "border"])
        m = self.chat(ran(0, 'sh("sleep 9")', "", False, ""), {**DONE, "stopped": True})
        self.assertEqual(joints(m)[1], "border")
        m = self.chat(spawned(0, "count", numbered([dict(bad), dict(good), dict(live)]), running=True, ok=None), busy=True)
        self.assertEqual(joints(m), ["", "warn", "warnerror", "warnborder", "warnwarn", "warn"])

    def test_time_is_never_cut(self):
        for width in (30, 60, 72, 100):
            for text in ('f("a")', 'f("' + "long " * 60 + '")'):
                line = self.texts(self.chat(ran(0, text, "x", seconds=754, memory=1.2e9)), width)[0]
                self.assertTrue(line.endswith(")  12m 34s  1.2 GB"), line)
                self.assertLessEqual(len(line), width)
        rows = [self.texts(self.chat(ran(0, 'f("' + "long " * 60 + '")', "x", seconds=s)))[0].split("  ")[1] for s in (2, 23, 75)]
        self.assertEqual(len(set(rows)), 1)  # counting on does not move the call

    def live(self, *items):
        m = self.chat({"kind": "user", "text": "go", "n": 100}, *items, busy=True)
        self.now = [1000.0]
        clock = types.SimpleNamespace(monotonic=lambda: self.now[0])
        for name in ("window", "entry", "thought", "draw", "writing"):
            m.piece(name)
            m.loaded[name].time = clock
        for it in items:
            if it["kind"] == "try":
                it["started"] = 1000.0
        return m

    def later(self, m, seconds=0.2, width=72):
        self.now[0] += seconds
        return self.texts(m, width)[2:]

    def test_a_running_call_shows_its_last_lines(self):
        it = ran(1, 'sh("x")', "", None, "", running=True)
        m = self.live(it)
        self.assertEqual(self.later(m)[1:], ["  └ running"])
        heights = []
        for n in range(1, 30):
            it["output"] += f"line {n} " + "wide " * 40 + "\n"
            rows = self.later(m)
            heights.append(len(rows))
            self.assertTrue(rows[-2].startswith(f"  │ line {n} wide"), rows)
        self.assertEqual(heights, [3, 4, 5, 6] + [7] * 25)
        self.assertEqual({r["bg"] for r in m.transcript(72)[2:]}, {None})
        self.assertTrue(all(sum(m.cells(s[0]) for s in r["spans"]) <= 72 for r in m.transcript(72)))
        self.assertEqual(m.transcript(72)[4]["spans"][1], ["│ ", "warn"])

    def test_a_progress_bar_overwrites_its_line(self):
        m = Pieces()
        self.assertEqual(m.tail("start\n" + "".join(f"\r{n}%" for n in range(50))), ["start", "49%"])
        self.assertEqual(m.tail("10%\r"), ["10%"])
        self.assertEqual(m.tail(["a\n", "b", "c\r\n", "\x1b[31mred\x1b[0m\n"]), ["a", "bc", "red"])
        it = ran(1, 'sh("x")', "", None, "", running=True, latest="58%")
        m = self.live(it)
        for n in range(20):
            it["tail"] = m.tail("get\n" + f"{n}%\r")
            rows = self.later(m)
        self.assertEqual(rows[1:], ["  │ get", "  │ 19%", "  └ running 19%"])

    def test_a_fast_stream_shows_whole_lines(self):
        text = "".join(f"line {n}\n" for n in range(5000))
        self.assertEqual(Pieces().tail(text + "li")[-1], "line 4999")
        self.assertEqual(Pieces().tail("Password: ")[-1], "Password:")

    def test_the_code_is_not_said_twice(self):
        m = self.live()
        m.s.update(lock=threading.RLock(), count=200, version=0)
        for code, want in (('sh("sleep 1")', []), ("a = 1\nfor b in c:\n    a += b", ["  │ a = 1", "  │ for b in c:", "  │     a += b"])):
            m.writing(m.s["agent"], [{"function": {"name": "python", "arguments": json.dumps({"code": code, "note": "add"})}}])
            self.assertTrue(any("│" in x for x in self.later(m)))
            m.writing(m.s["agent"], item=ran(0, code, "", None, "", running=True, calls=[], started=self.now[0]))
            self.assertEqual([x for x in self.later(m) if "│" in x], want)

    def test_the_window_never_shrinks_while_it_runs(self):
        it = ran(1, "f()", "", None, "", running=True)
        m = self.live(it)
        it["tail"] = ["a", "b", "c", "d"]
        self.assertEqual(len(self.later(m)), 6)
        it["tail"] = ["another program"]
        self.assertEqual(self.later(m)[1:], ["  │ a", "  │ b", "  │ c", "  │ d", "  │ another program", "  └ running"])

    def test_the_window_folds_when_the_next_thing_begins(self):
        it = ran(1, 'sh("x")', "a\nb\nc", None, "", running=True)
        m = self.live(it)
        tall = len(self.later(m))
        it.update(running=False, ok=True)
        self.assertEqual(self.later(m), ['  sh("x")  1.0s', "  │ a", "  │ b", "  │ c", "  └ 3 lines"])
        m.s["agent"]["items"].append(ran(2, 'sh("y")', "", None, "", running=True, started=1000.0))
        rows = self.later(m)
        self.assertEqual([x.strip().split("  ")[0] for x in rows if x], ["sh", "│ x", "└ y"])
        self.assertGreaterEqual(len(rows), tall)
        m.s["agent"]["items"][-1].update(running=False, ok=True, output="x")
        m.s["agent"]["items"].append({"n": 3, "kind": "text", "text": "Done.", "done": False})
        rows = self.later(m)
        self.assertFalse([x for x in rows if x.startswith("    │")])
        self.assertGreaterEqual(len(rows), tall)
        m.s["agent"]["busy"] = False
        self.assertEqual(len(self.later(m)), len(rows))  # nor when the turn ends

    def test_what_the_owner_closed_stays_closed(self):
        it = ran(1, 'sh("x")', "a\nb", None, "", running=True)
        m = self.live(it)
        self.later(m)
        m.act(m.transcript(72)[3]["act"])
        it["output"] += "\nc"
        self.assertEqual(self.later(m)[1:], ["  └ running"])
        m.act(m.transcript(72)[3]["act"])  # the result row opens all of it
        self.assertIn("    c", self.later(m))

    def test_several_share_the_room(self):
        for n, want in ((2, [3, 3]), (4, [3] * 4), (6, [1, 3, 3, 3, 1, 1]), (12, [1] * 12), (14, [0, 0] + [1] * 12)):
            jobs = [{"task": f"job {k}", "items": numbered([ran(0, f'sh("{k}")', "", None, "", running=True, tail=[f"job{k} line {i}" for i in range(9)])])} for k in range(n)]
            m = self.live({**ran(1, "x", "", None, "", running=True), "code": "spawn(tasks)\nmore()", "note": "work",
                           "calls": [{"call": "spawn", "name": "spawn", "ok": True, "running": True, "agents": jobs}]})
            m.s["ui"]["open"] = {("calls", (1, -1))}
            for k, job in enumerate(jobs):
                job["items"][0]["started"] = float(k)
            text = "\n".join(self.later(m, width=100))
            got = [text.count(f"│ job{k} line ") for k in range(n)]
            self.assertLessEqual(sum(got), 12)
            self.assertEqual(sorted(got), sorted(want))
            self.assertEqual(got, sorted(got))  # the newest have the most

    def test_a_child_keeps_its_height(self):
        """In a running child the next call begins without moving what stands below it."""
        first = [ran(0, 'sh("a")', "", None, "", running=True, tail=["1", "2", "3"])]
        other = [ran(0, 'sh("z")', "", None, "", running=True, tail=["z"])]
        script = {**ran(1, "x", "", None, "", running=True), "code": "spawn(tasks)\nmore()", "note": "work", "calls": [{"call": "spawn", "name": "spawn", "ok": True, "running": True,
                  "agents": [{"task": "one", "items": first}, {"task": "two", "items": other}]}]}
        m = self.live(script)
        place = lambda: next(i for i, x in enumerate(self.later(m)) if "two" in x)
        at = place()
        first[0].update(running=False, ok=True, output="1\n2\n3")
        self.assertEqual(place(), at)
        first.append(ran(1, 'sh("b")', "", None, "", running=True))
        for tail in ([], ["1"]):
            first[-1]["tail"] = tail
            self.assertEqual(place(), at)
        m.act(next(r["act"] for r in m.transcript(72) if r["act"] and r["act"][1][0] == "shut"))
        self.assertFalse([x for x in self.later(m) if x.strip() == "│ │"])  # a window closed by hand leaves no gap

    def test_code_is_shown_while_it_is_written(self):
        m = self.live()
        m.s.update(lock=threading.RLock(), count=200, version=0)
        agent, code = m.s["agent"], "def get_audio(query):\n    \"\"\"Loads é a song.\"\"\"\n    a = 1\n    b = 2\n    c = 3\n    return query\n"
        sent, heights, names = json.dumps({"name": "get_audio", "code": code, "note": "new"}), [], []
        for size in range(0, len(sent) + 3, 3):
            self.now[0] += 0.2
            m.writing(agent, [{"function": {"name": "make", "arguments": sent[:size]}}])
            rows = self.later(m)
            names.append(rows[0].strip().split("  ")[0])
            heights.append(len(rows))
            self.assertEqual(rows[-1], "  └ writing")
        self.assertEqual(heights, sorted(heights))
        self.assertEqual((heights[0], heights[-1]), (2, 7))
        self.assertEqual((names[0], names[-1]), ("make()", 'make("get_audio")'))
        self.assertEqual(rows[-2], "  │     return query")
        self.assertIn(["return", "keyword"], m.transcript(72)[7]["spans"])
        n, count = agent["items"][-1]["n"], len(agent["items"])
        real = m.writing(agent, item=attempt(0, "get_audio", "new", "version 1", event="made", code=code, output=""))
        self.assertEqual((agent["items"][-1], real["n"], len(agent["items"])), (real, n, count))
        self.assertEqual(self.later(m)[1:-1], rows[1:-1])
        self.now[0] += 1
        m.writing(agent, [{"function": {"name": "python", "arguments": '{"code": "1'}}])
        self.assertEqual([x for x in self.later(m) if x][-3:], ["  python()", "  │ 1", "  └ writing"])
        m.writing(agent)
        self.assertEqual(len(agent["items"]), count)

    def test_a_long_thought_rolls_calmly(self):
        words = " ".join(f"word{i}" + "x" * (i % 7) for i in range(3000))
        for speed in (3, 9, 4000):  # letters in each twentieth of a second: slow, usual, very fast
            it = {"kind": "thought", "text": "", "done": False, "seconds": 0, "n": 1}
            m, last, steps, seen = self.live(it), None, 0, []
            for tick in range(400):
                it["text"] = words[:tick * speed]
                rows = [x for x in self.later(m, 0.05) if x]
                self.assertLessEqual(len(rows), 6)
                if tick < 9:
                    self.assertEqual(rows, [])  # a short one does not flash
                if last and rows[1:] != last[1:]:
                    steps += 1
                    if speed < 100 and len(last) == 6 and rows[1] == last[1]:
                        self.assertEqual(rows[1:5], last[1:5])  # new words only join the last row
                    elif speed < 100 and len(last) == 6:
                        self.assertEqual(rows[1:5], last[2:5] + [rows[4]])  # all of them move up by one
                last = rows or None
                seen.append(len(rows))
            self.assertLessEqual(steps, 400 * 0.05 / 0.25 + 1)
            self.assertEqual(seen, sorted(seen))
            self.assertTrue(rows[0].startswith("  Thinking "))
            self.assertTrue(all(x.startswith("  │ ") for x in rows[1:]))
            it.update(done=True, seconds=20.0)
            self.assertEqual(self.later(m)[0], "  Thought 20.0s")
            m.s["agent"]["items"].append({"n": 2, "kind": "text", "text": "Done.", "done": False})
            rows = self.later(m)
            self.assertEqual([x for x in rows if x], ["  Thought 20.0s", "  Done."])
            self.assertGreaterEqual(len(rows), 6 if speed > 3 else 3)
            m.act(m.transcript(72)[2]["act"])
            opened = [x for x in self.later(m) if x.startswith("    ")]
            self.assertEqual(" ".join(x.strip() for x in opened), " ".join(it["text"].split()))

    def test_a_model_without_reasoning_only_has_the_line(self):
        it = {"kind": "thought", "text": "", "done": False, "seconds": 0, "n": 1}
        m = self.live(it)
        self.later(m)
        self.assertEqual(self.later(m, 1.0), ["  Thinking 1.0s"])

    def test_the_light_moves_softly_and_in_step(self):
        shimmer = Pieces().piece("draw").shimmer
        glow = lambda i, now: int(shimmer(i, now).split(":")[-1]) if ":" in shimmer(i, now) else 0
        frames = [[glow(i, n / 25) for i in range(7)] for n in range(53)]
        self.assertGreaterEqual(max(max(f) for f in frames), 30)
        for a, b in zip(frames, frames[1:]):
            self.assertLessEqual(max(abs(x - y) for x, y in zip(a, b)), 7)  # of 32: no hard steps in time
        for f in frames:
            self.assertLessEqual(max(abs(x - y) for x, y in zip(f, f[1:])), 12)  # nor between two letters
        self.assertEqual(frames[-3], [0] * 7)

    def test_only_what_changed_is_sent(self):
        m, sent = Pieces(), []
        m.loaded["term"] = types.SimpleNamespace(term=lambda do, text: sent.append(text))
        draw = m.draw
        old = draw("grid", 40, 3)
        draw("put", old, 0, 1, "名前 running here", "text")
        draw("send", old, None, True)
        new = [list(r) for r in old]
        draw("put", new, 5, 1, "R", "warn")
        draw("send", new, None)
        self.assertIn("\x1b[2;6H", sent[-1])
        self.assertNotIn("unning", sent[-1])
        more = [list(r) for r in new]
        draw("put", more, 0, 1, "ab", "text")
        draw("send", more, None)
        self.assertIn("\x1b[2;1H", sent[-1])
        draw("send", [list(r) for r in more], None)
        self.assertEqual(len(sent), 3)

    def test_thinking(self):
        thought = {"kind": "thought", "text": "I should look first.", "done": False, "seconds": 0}
        m = self.chat({"kind": "user", "text": "go"}, thought, busy=True)
        self.assertEqual(len(m.transcript(72)), 1)  # nothing flashes
        m.s["ui"]["since"] = m.s["ui"]["since"][0], time.monotonic() - 3.2
        self.assertEqual(self.texts(m)[2], "  Thinking 3.2s")
        thought.update(done=True, seconds=3.21)
        self.assertEqual(self.texts(m)[2], "  Thought 3.2s")
        m.act(m.transcript(72)[2]["act"])
        self.assertEqual(self.texts(m)[3], "    I should look first.")
        m.act(m.transcript(72)[2]["act"])
        thought.update(text="")
        self.assertIsNone(m.transcript(72)[2]["act"])
        thought.update(seconds=0.4)
        self.assertEqual(len([x for x in self.texts(m) if x]), 1)

    def test_no_arrows_anywhere(self):
        for name in sorted(os.listdir(PIECES)):
            if name.endswith(".py"):
                with open(os.path.join(PIECES, name)) as f:
                    self.assertFalse(set(f.read()) & set("▸▾▶▼›❯→↓↑»"), name)

    def test_no_row_is_too_wide(self):
        wide = [ran(800, 'f("' + "青い空" * 40 + '")', "名前" * 60), {"n": 999, "kind": "text", "done": True, "text": "| 名前 | " + "word " * 30 + "|\n|---|---|\n| ❤️ 你好 | `" + "x" * 90 + "` |\n\n- a\n  - b " + "long " * 40 + "\n> quote\n\n## Title\n1. one\n2. two"}]
        for width in (30, 60, 72, 90, 130):
            m = Pieces(story() + wide + [spawned(901, "look " * 40, story() + wide)])
            for _ in range(3):
                rows = m.transcript(width)
                for r in rows:
                    self.assertLessEqual(sum(m.cells(s[0]) for s in r["spans"]), width, r)
                m.s["ui"]["open"] |= {r["act"][1] for r in rows if r["act"] and r["act"][0] == "open"}

    def test_long_calls_keep_both_ends(self):
        m = self.chat(ran(0, 'sh("yt-dlp ' + "--option " * 30 + 'the end")', "x"))
        line = self.texts(m)[0]
        self.assertTrue(line.startswith('  sh("yt-dlp') and line.endswith('the end")  1.0s') and "…" in line, line)
        m.act(m.transcript(72)[0]["act"])
        self.assertEqual("".join(x.strip() for x in self.texts(m)[2:]).count("--option"), 30)

    def test_long_chat_is_fast(self):
        one, items = story(), []
        while len(items) < 6000:
            items += [{**it, "n": len(items) + i} for i, it in enumerate(one)]
        m = Pieces(items)
        self.assertGreater(len(m.transcript(100)), 4000)
        t = time.perf_counter()
        for _ in range(5):
            m.transcript(100)
        self.assertLess((time.perf_counter() - t) / 5, 0.05)

    def test_every_color_exists(self):
        m = Pieces(story() + [spawned(900, "look", story())])
        m.s["ui"]["open"] = {r["act"][1] for r in m.transcript(90) if r["act"] and r["act"][0] == "open"}
        colors, seen = m.theme(), set()
        for r in m.transcript(90):
            self.assertIn(r["bg"] or "base", colors)
            seen |= {s[1].split()[0] for s in r["spans"]}
        self.assertLessEqual(seen, set(colors))
        self.assertGreater(len(seen), 10)

    def test_code_and_commands_are_colored(self):
        m = Pieces()
        tones = lambda spans: {s[0].strip(): s[1].split()[0] for s in spans if s[0].strip()}
        self.assertEqual(tones(m.piece("entry").spans('f("a", size=3)', 60)), {"f": "tool", "(": "soft", '"a"': "string", ",": "soft", "size": "input", "=": "soft", "3": "number", ")": "soft"})
        got = tones(m.piece("entry").spans('sh("yt-dlp -x song | tail")', 60))
        self.assertEqual((got["yt-dlp"], got["-x"], got["song"], got["tail"]), ("builtin", "input", "string", "builtin"))
        got = tones(m.highlight("ERROR: see /tmp/a.log, 12 lines", "output"))
        self.assertIn(["~/lib/__init__.py:35", "input"], m.highlight("~/lib/__init__.py:35: old", "output"))
        self.assertEqual((got["ERROR"], got["/tmp/a.log"], got["12"]), ("error", "input", "number"))

    def test_table_keeps_every_word(self):
        m = Pieces()
        rows = flat(m.markdown("| Name | About | Count |\n|---|---|---:|\n| a | " + " ".join(f"w{i}" for i in range(40)) + " | 1,200 |", 50))
        text = " ".join(rows).split()
        for i in range(40):
            self.assertIn(f"w{i}", text)
        self.assertTrue(rows[2].endswith("1,200"))

    def test_own_files_are_not_shown(self):
        files = [{"path": p, "add": 1, "del": 0, "rows": []} for p in ("/tmp/store/history/a/0001.py", "/tmp/store/pieces/a.py", "notes/history/b.txt")]
        m = Pieces([{**DONE, "n": 1, "files": files}])
        m.s["home"] = "/tmp/store"
        self.assertEqual([x.strip() for x in flat(m.transcript(100))], ["notes/history/b.txt  +1"])

    def test_the_change_a_call_made_to_a_file_opens(self):
        m = Pieces()
        diff = m.piece("watch").changes("one\ntwo\n", "one\nthree\n")  # what the core records
        it = ran(1, 'write("a.txt", "one")', "", True, "+1 -1")
        it["calls"][0]["diff"] = diff
        m.s["agent"]["items"] = [it, {**DONE, "n": 2, "files": [{"path": "a.txt", **diff}]}]
        self.assertIn("└ +1 -1", self.texts(m)[1])
        for act in {r["act"] for r in m.transcript(80) if r["act"]}:
            m.act(act)
        self.assertEqual(sum("+ three" in x for x in self.texts(m)), 2)

    def test_several_changed_files_are_named(self):
        m = Pieces()
        calls = [{**ran(1, "x")["calls"][0], "call": f'changed("{name}")', "name": "changed", "diff": {"path": name, "add": 1, "del": 0, "rows": [[1, "+", name[0]]]}}
                 for name in ("a.txt", "b.txt")]
        m.s["agent"]["items"] = [{**ran(1, "work()"), "calls": calls},
                                 {**DONE, "n": 2, "files": [{"path": "p.jpg", "word": "replaced", "rows": []}, {"path": "q.txt", "word": "deleted", "add": 0, "del": 3, "rows": []}]}]
        self.assertEqual([x.strip() for x in self.texts(m)[-2:]], ["p.jpg  replaced", "q.txt  deleted  -3"])
        m.act(m.transcript(72)[1]["act"])
        self.assertEqual([x.strip() for x in self.texts(m)[2:6]], ["a.txt", "+ a", "b.txt", "+ b"])

    def test_a_made_tool_shows_its_last_lines(self):
        m = self.chat(attempt(0, "report", "", "x"))
        self.assertEqual(self.texts(m), ['  report("a 0")  1.0s', "  │ line 37", "  │ line 38", "  │ line 39", "  └ 40 lines"])
        was = copy.deepcopy(m.transcript(72))
        for at in (1, 4):
            m.act(was[at]["act"])
            self.assertEqual(self.texts(m)[1:3], ["  └ 40 lines", "    line 0"])
            m.act(was[at]["act"])
            self.assertEqual(m.transcript(72), was)
        for it, count in ((attempt(0, "report", "", "7", output="7"), 0), (attempt(0, "report", "", "done", output=""), 0), (attempt(0, "report", "", "no", False), 0),
                          (attempt(0, "report", "", "2 items", output="['" + "a" * 50 + "', 'b']"), 0), (ran(0, 'sh("ls")', "a\nb\nc\nd"), 0), (ran(0, 'report("x")', "a\nb\nc\nd"), 3)):
            m = self.chat(it)
            m.s["tools"] = ["report"]
            self.assertEqual(len(m.transcript(72)), 2 + count, it["call"])
        m = self.chat({"kind": "user", "text": "go"}, attempt(1, "report", "", "", None, running=True), busy=True)
        before = self.texts(m)
        m.s["agent"]["items"][1].update(running=False, ok=True, result="x")
        self.assertEqual(self.texts(m)[3:-1], before[3:-1])  # it ends: nothing moves
        m.s["agent"]["items"].append({"kind": "text", "text": "the end", "done": True, "n": 3})
        self.assertEqual(self.texts(m)[3:9], ["  │ line 37", "  │ line 38", "  │ line 39", "  └ 40 lines", "", "  the end"])

    def test_a_structure_is_never_shown_as_its_repr(self):
        import collections, dataclasses, datetime, decimal
        shape = Pieces().shape

        @dataclasses.dataclass
        class Sale:
            name: str
            amount: float

        class Strange(dict):
            def __len__(self):
                raise RuntimeError("no")

            __repr__ = __str__ = __len__

        class Silent:
            __repr__ = __str__ = lambda self: 1 / 0
        Point = collections.namedtuple("Point", "x y")
        day, rows = datetime.date(2026, 12, 1), [{"n": i, "name": "Anna " * i, "none": None} for i in range(6)]
        for value, words, cells in (
                (rows, "6 rows", ["3", "Anna Anna Anna", ""]), ((rows, collections.OrderedDict(a=1), ["x"], "text"), "6 rows", ["3", "Anna Anna Anna", ""]),
                (([], {"a": [1, 2], "b": {"c": 1}}), "2 items", ["a", "1, 2"]), (collections.OrderedDict(a=1.5), "1 item", ["a", "1.5"]), ([], "0 items", None),
                (Sale("Ben", 7.0), "2 items", ["name", "Ben"]), ([Sale("Ben", 7.0)], "1 row", ["Ben", "7.0"]), (Point(1, 2), "2 items", ["x", "1"]),
                ((("a", 1), ("b", 2)), "2 rows", ["a", "1"]), (("a", 2, day), "3 items", ["a"]), ({3}, "1 item", ["3"]), ({"k": 1}.items(), "1 row", ["k", "1"]),
                ([day, decimal.Decimal("1.50")], "2 items", ["2026-12-01"]), ([Silent()], "1 item", ["Silent"]), (Silent(), "Silent", None), (iter([1]), "list_iterator", None)):
            found = shape(value)
            json.dumps(found)
            self.assertEqual(Pieces().piece("shape").words(found), words)
            self.assertEqual(found["rows"][0] if found["rows"] else None, cells, words)
        for value in (None, "text", 7, 2.5, True, day, Strange(a=1)):
            self.assertIsNone(shape(value))
        begun, loop = time.monotonic(), []
        loop.append(loop)
        big = [[10 ** 100000] * 100000, "x" * 10 ** 7, {i: i for i in range(10 ** 6)}, loop]
        self.assertLess(len(json.dumps(shape(big))), 1200)
        self.assertLess(time.monotonic() - begun, 0.5)

    def test_a_structure_in_the_chat(self):
        rows = [{"Line": i, "Name": name, "Amount": amount, "Note": "a long remark that does not fit " * 3} for i, name, amount in ((2, "Anna", 12.5), (3, "Ben", 7.0), (4, "Clara; M.", 100.0))]
        value = (rows, {"Anna": 10.0}, "raw\ntext")
        m = self.chat(attempt(0, "clean", "", "3 items", output=repr(value), shape=Pieces().shape(value)))
        for width in (76, 96):
            shown = self.texts(m, width)
            self.assertEqual([len(shown), shown[-1]], [5, "  └ 3 rows"])
            self.assertTrue(shown[1].startswith("  │ 2  Anna        12.5  a long remark"), shown[1])
            self.assertFalse([x for x in shown if "{" in x or len(x) > width])
        m.act(m.transcript(96)[-1]["act"])
        m.act(m.transcript(96)[-1]["act"]) if "more lines" in self.texts(m, 96)[-1] else None
        shown = self.texts(m, 96)
        self.assertLessEqual(max(map(len, shown)), 96)
        self.assertTrue(any(x.strip() == "Anna: 10.0" for x in shown))
        self.assertNotIn("\\n", "".join(shown))
        old = "([{'Line': 2, 'Name': 'Anna'}, {'Line': 3, 'Name': 'Ben'}], OrderedDict({'Anna': 10.0}), Row(x=1), 'raw')"
        for it, want in ((attempt(0, "clean", "", "3 items", output=old), "2 rows"), (ran(0, "clean('a')", old), "2 rows"), (ran(0, "f()", "[broken <obj>]"), "[broken <obj>]"),
                         (ran(0, "f()", "{'a': 1}", shape=shape_of({"a": 1})), "1 item"), (ran(0, "f()", "<Foo object at 0x7f>", shape={"rows": [], "count": None, "word": "Foo"}), "Foo")):
            self.assertEqual(self.texts(self.chat(it))[1:], ["  └ " + want])

    def script(self, n, note, output="ok", ok=True, result=None, **more):
        """A run of python that only its note tells apart."""
        return {**ran(n, "x", output, ok, result or output.split("\n")[-1]), "code": f"a = {n}\nprint(a)", "note": note, "calls": [], "seconds": 0.1, **more}

    def test_runs_of_one_function_share_its_name(self):
        lines, thought = "\n".join(map(str, range(9))), {"kind": "thought", "text": "hm", "done": True, "seconds": 4.0}
        run = [self.script(0, "look at the config"), self.script(0, "list the models", lines, seconds=3), thought, self.script(0, "ask it", "KeyError: 'a'", False, "KeyError: 'a'"),
               {"kind": "notice", "text": "Monolith changed: theme."}, self.script(0, "count", "one\ntwo\nthree"), dict(thought)]
        for it in run:
            it.pop("n", None)
        m = self.chat(*run, attempt(8, "shot", "", "x", output="x"), attempt(9, "shot", "", "x", output="x"))
        self.assertEqual(self.texts(m), ["  python", "  │ look at the config  ok", "  │ list the models  9 lines  3.0s", "  │ Thought 4.0s", "  │ ask it  failed: KeyError: 'a'",
                                         "  │ Monolith changed: theme.", "  └ count  three", "  Thought 4.0s", "", '  shot("a 8")  1.0s', "  └ x", "", '  shot("a 9")  1.0s', "  └ x"])
        bad = m.transcript(72)[4]["spans"]
        self.assertEqual((bad[1], bad[-1][1]), (["│ ", "error"], "error bold"))

    def test_the_same_failure_is_said_once(self):
        no = lambda note, why="KeyError: 'a'": self.script(0, note, why, False, why)
        some = [no("first"), no("second"), no("third"), no("fourth", "KeyError: 'b'"), self.script(0, "fifth")]
        for it in some:
            it.pop("n")
        m = self.chat(*some)
        self.assertEqual(self.texts(m)[1:], ["  │ third  failed 3 times: KeyError: 'a'", "  │ fourth  failed: KeyError: 'b'", "  └ fifth  ok"])
        m.act(m.transcript(72)[1]["act"])
        said = self.texts(m)
        self.assertEqual([x for x in said if "# " in x], ["  │ # first", "  │ # second", "  │ # third"])
        self.assertEqual(sum(x == "  │ KeyError: 'a'" for x in said), 1)

    def test_nothing_moves_when_a_group_begins_and_grows(self):
        m = self.chat({"kind": "user", "text": "go"}, busy=True)
        items, before = m.s["agent"]["items"], []
        for n in range(1, 6):
            items.append(self.script(n, f"step {n}", "", None, "", running=True))
            items[-1].update(running=False, ok=True, output=f"end {n}", result=f"end {n}")
            now = self.texts(m)
            for at, line in enumerate(before[4:-1], 4):  # the last joint becomes a line, all else stays
                self.assertEqual(now[at], line)
            self.assertEqual(len([x for x in now if x]), 3 if n == 1 else 2 + n)
            before = now

    def test_a_group_opens_to_code_and_then_output(self):
        m = self.chat(self.script(0, "one", "1\n2"), self.script(1, "two", "3\n4"))
        was = copy.deepcopy(m.transcript(72))
        m.act(was[1]["act"])
        rows = m.transcript(72)
        self.assertEqual(self.texts(m), ["  python", "  │ one  2", "  │ a = 0", "  │ print(a)", "  │", "  │ 1", "  │ 2", "  └ two  4"])
        self.assertEqual([r["bg"] for r in rows], [None, None, "opened", "opened", None, "opened", "opened", None])
        self.assertEqual({r["act"] for r in rows[1:7]}, {was[1]["act"]})
        m.act(rows[4]["act"])
        self.assertEqual(m.transcript(72), was)

    def test_nothing_opens_to_nothing(self):
        for it in (ran(0, 'sh("ls")', ""), ran(0, "f()", "x"), {"kind": "thought", "text": "", "done": True, "seconds": 3}, attempt(0, "report", "", "7", output="7")):
            self.assertEqual({r["act"] for r in self.chat(it).transcript(72)}, {None})
        m = Pieces(story() + [spawned(900, "look", story()), self.script(950, "a"), self.script(951, "b")])
        for act in {r["act"] for r in m.transcript(72) if r["act"] and r["act"][0] == "open"}:
            before = len(m.transcript(72))
            m.act(act)
            self.assertNotEqual(len(m.transcript(72)), before, act)
            m.act(act)

    def test_a_folded_past_says_what_is_inside(self):
        some = [self.script(n, f"step {n}", "KeyError: %d" % n if n < 2 else "ok", n > 1, seconds=2) for n in range(12)] + [ran(n, 'sh("ls")', "a") for n in range(20, 24)]
        m = self.chat(*some, dict(DONE, n=30))
        self.assertEqual(self.texts(m)[0], "  11 calls  python  2 failed  22.0s")
        self.assertEqual(self.texts(m)[1:3], ['  python("step 11")  2.0s', "  └ ok"])

    def test_commands_in_a_group(self):
        m = self.chat(ran(0, 'sh("git status")', "a\nb", seconds=0), ran(1, 'sh("ls -la", timeout=300)', "", False, "exit 2", seconds=0))
        self.assertEqual(self.texts(m), ["  sh", "  │ git status  2 lines", "  └ ls -la  failed: exit 2"])

    def test_the_tool_behind_a_note(self):
        call = {**ran(0, 'find("photos")')["calls"][0]}
        it = {**ran(0, "x", "a\nb\n['c']"), "code": "for x in find('photos'):\n    print(x)", "note": "run", "calls": [call]}
        m = self.chat(it)
        self.assertEqual(self.texts(m), ['  python("run")  1.0s', "  └ 3 lines"])
        m = self.chat(it)
        m.s["tools"] = ["find"]
        self.assertEqual(self.texts(m), ['  find("photos")  1.0s', "  └ 3 lines"])

    def test_paths_are_short(self):
        m = Pieces()
        m.s["agent"]["cwd"] = "/private/tmp/some/drive"
        home = os.path.expanduser("~")
        for text, want in (("saved /private/tmp/some/drive/Moss Garden.mp3", "saved Moss Garden.mp3"), ("saved /tmp/some/drive/a b.mp3", "saved a b.mp3"),
                           ("in /private/tmp/some/drive", "in ."), ("/private/tmp/some/drive2/a", "/private/tmp/some/drive2/a"), (home + "/Music/a.mp3", "~/Music/a.mp3"),
                           ("https://tube.example/watch/a/b?v=1", "https://tube.example/watch/a/b?v=1"), ("/usr/" + "long/" * 12 + "song.mp3", "/usr/…/song.mp3")):
            self.assertEqual(m.short(text, True), want)

    def test_a_long_string_keeps_one_tone(self):
        rows = Pieces().piece("detail").code('def f():\n    """Do this with that,\n    then import it.\n    """\n    return 1', 80)
        self.assertEqual({s[1] for s in rows[2]}, {"string"})


if __name__ == "__main__":
    unittest.main()
