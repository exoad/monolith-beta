import json, os, re, select, subprocess, sys, tempfile, threading, time, unittest, unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from fake_server import FakeServer, rows


def boot(home, **more):
    """A program in this process, made as the start stub does it."""
    path = ROOT / "monolith" / "pieces" / "loader.py"
    m = type("M", (), {})()
    m.s = {"home": Path(home).resolve(), "shipped": path.parent, **more}
    old, sys.argv = sys.argv, ["mono", "run"]
    try:
        exec(compile(path.read_text(), str(path), "exec"), space := {"m": m})
        space["loader"](m)
    finally:
        sys.argv, sys.excepthook = old, sys.__excepthook__
    return m


def py(code):
    return "python", {"code": code, "note": "look"}


def keep(name):
    return "make", {"name": name, "note": "new"}


def make(name, code):
    """Define it in python, then keep it; play() leaves the first of the two out of the tries it returns."""
    return [("python", {"code": code, "note": "define"}), keep(name)]


class Core(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=os.name == "nt")  # there no file goes that is still open
        self.addCleanup(folder.cleanup)
        self.home, cwd, out, err = Path(folder.name) / "home", os.getcwd(), sys.stdout, sys.stderr
        env, temp, start = dict(os.environ), tempfile.tempdir, threading.Thread.start
        begin = subprocess.Popen.__init__
        self.addCleanup(lambda: (os.environ.clear(), os.environ.update(env), setattr(tempfile, "tempdir", temp),
                                 setattr(threading.Thread, "start", start), setattr(subprocess.Popen, "__init__", begin)))
        os.environ["USERPROFILE"] = folder.name + "/user"  # the home folder on Windows: no test comes near the real one
        (Path(folder.name) / "work").mkdir()
        os.chdir(Path(folder.name) / "work")
        self.addCleanup(lambda: (os.chdir(cwd), setattr(sys, "stdout", out), setattr(sys, "stderr", err)))
        self.m = boot(self.home)

    def play(self, *steps, text="go", agent=None):
        """One turn against the script; returns the agent and its tries."""
        self.server = FakeServer(*[one for step in steps for one in (step if isinstance(step, list) else [step])])
        self.addCleanup(self.server.close)
        self.m.config({"model": "f", "models": {"f": {"base_url": self.server.url, "model": "f", "context": 100000}}})
        agent = agent or self.m.new_agent()
        self.m.turn(agent, text)
        return agent, [i for i in agent["items"] if i["kind"] == "try" and i["note"] != "define"]

    def stopped_after(self, step, ready):
        """Seconds that stop takes once ready(agent) is true."""
        self.play("x")
        self.server.steps = [step, "never"]
        agent = self.m.new_agent()
        self.m.send("go", agent)
        while not ready(agent):
            time.sleep(0.02)
        time.sleep(0.2)
        begun = time.monotonic()
        self.m.stop(agent)
        while agent["busy"]:
            time.sleep(0.02)
        self.assertTrue(agent["items"][-1]["stopped"])
        return time.monotonic() - begun

    def mono(self, *words):
        env = {**os.environ, "MONOLITH_HOME": str(self.home), "PYTHONPATH": str(ROOT)}
        return subprocess.run([sys.executable, "-m", "monolith", *words], env=env, capture_output=True, text=True)

    def test_the_selfcheck_leaves_a_living_program_alone(self):
        import urllib.request
        m = boot(tempfile.mkdtemp())
        before = m.s["home"], m.s.get("agent"), urllib.request.OpenerDirector.open
        self.assertEqual(m.selfcheck(), 0)
        self.assertEqual((m.s["home"], m.s.get("agent"), urllib.request.OpenerDirector.open), before)

    def test_a_living_screen_never_shows_the_sample_chat(self):
        m = boot(tempfile.mkdtemp())
        m.s["agent"], m.s["ui"], seen, over = m.new_agent(), {}, set(), threading.Event()
        watch = threading.Thread(target=lambda: [seen.add((id(m.s["agent"]), id(m.s["ui"]), m.s["tty_out"])) for _ in iter(over.is_set, True)], daemon=True)
        watch.start()
        self.assertRegex(m.selfdraw(), r"(?s)  Hello\n.*Some bold words.*│ Ask anything.*Which\?")  # to be looked at
        (m.s["home"] / "pieces").mkdir(parents=True)
        (m.s["home"] / "pieces" / "status.py").write_text("def status(width):\n    return no_such_name, ''\n")
        with self.assertRaisesRegex(Exception, "The self-check failed: NameError: name 'no_such_name' is not defined"):
            m.selfdraw()
        over.set(), watch.join()
        self.assertEqual(len(seen), 1)

    def test_the_sample_chat_is_in_the_folder_of_the_check(self):
        self.m.edit("status", '    folder = str(agent.get("cwd") or "")\n', '    folder = str(agent.get("cwd") or "")\n'
                    '    assert not m.checking() or os.path.samefile(folder, m.s["home"].parent), folder\n')
        self.assertTrue(self.m._changed("status"))

    def test_names_of_models(self):
        m, names = self.m, self.m.piece("config")
        for url, model, name in (("https://api.x.ai/v1", "grok-4.7", "xai/grok-4.7"), ("https://openrouter.ai/api/v1", "anthropic/claude-5", "openrouter/anthropic/claude-5"),
                                 ("https://openrouter.ai/api/v1", "openrouter/auto", "openrouter/auto"), ("https://api.openai.com/v1", "gpt-6-sol", "openai/gpt-6-sol"),
                                 ("https://api.anthropic.com/v1", "claude-5", "anthropic/claude-5"), ("http://127.0.0.1:11434/v1", "qwen4:35b", "ollama/qwen4:35b"),
                                 ("http://localhost:1234/v1", "qwen/qwen4", "lmstudio/qwen/qwen4"), ("http://127.0.0.1:8080/v1", "/models/a b/Qwen4-Q4.gguf", "llama.cpp/Qwen4-Q4"),
                                 ("http://[::1]:8000/v1", "Qwen/Qwen4", "vllm/Qwen/Qwen4"), ("http://localhost:9/v1", "C:\\models\\q.GGUF", "local/q"),
                                 ("http://Box.lan.example:8080/v1", "qwen4", "box/qwen4"), ("http://203.0.113.7:8080/v1", "qwen4", "203.0.113.7/qwen4"), ("", "x", ""), ("http://a/v1", "", "")):
            self.assertEqual(names.called({"base_url": url, "model": model}), name)
        entry = lambda host, model, **more: {"base_url": f"https://{host}.example/v1", "model": model, **more}
        old = {"model": "other", "models": {"other": entry("one", "a"), "main": entry("two", "b"), "warm": entry("one", "a", temperature=1), "x": entry("one", "c")}}
        self.home.mkdir(exist_ok=True)
        path = self.home / "config.json"
        path.write_text(json.dumps(old))
        agent = m.new_agent()
        self.assertEqual((agent["model"], [row[0] for row in m.piece("user")._models()]), ("one/a", ["one/a", "one/c", "two/b", "warm"]))
        self.assertEqual(json.loads(path.read_text()), old)
        m.config({"yes": "chat"})
        self.assertEqual(json.loads(path.read_text()), {**old, "yes": "chat"})
        for said, name in (("main", "two/b"), ("one/c", "one/c"), ("warm", "warm"), ("one/a", "one/a")):
            m.set_model(said)
            self.assertEqual((agent["model"], json.loads(path.read_text())["model"], json.loads(path.read_text())["models"]), (name, name, old["models"]))
        m.set_model("warm")
        self.assertEqual(m.piece("model").settings(agent)[0], old["models"]["warm"])
        with self.assertRaisesRegex(Exception, "There are: one/a, two/b, warm, one/c"):
            m.piece("model").settings({"model": "gone"})

    def test_the_agent_sees_all_pieces_and_every_earlier_chat(self):
        self.play("there you are", text="where is the\nblue invoice")
        agent, tries = self.play(py("m.pieces()"), py("print(m.sessions())"), py("[r['id'] for r in m.sessions() if 'there you ' + 'are' in m.sessions(r['id']) and 'there you ' + 'are' in read(r['path'])]"), "ok")
        told = [message["content"] for message in agent["messages"] if message["role"] == "tool"]
        self.assertEqual([line.split(": ")[0] for line in told[0].split("\n")], sorted(self.m.s["source"]))
        self.assertIn("m.sessions()", self.m.prompt(agent))
        mine, old = self.m.sessions()
        self.assertEqual(told[1:], [f"{agent['id']}: go\n{old['id']}: where is the blue invoice", repr([old["id"]])])
        self.play(py("write('chat.md', m.sessions(m.sessions()[0]['id']))"), "ok", text="save this chat", agent=agent)
        saved = Path("chat.md").read_text()
        self.assertTrue(saved.startswith("User: go\n\nm.pieces()\n-> ") and saved.endswith("\n\nok\n\nUser: save this chat"), saved)
        self.assertEqual((self.m.sessions(old["id"]), self.m.s["agent"]), ("User: where is the\nblue invoice\n\nthere you are", agent))
        self.assertEqual(json.loads(json.dumps(self.m.pieces()))[0]["name"], "act")

    def test_walk_every_piece(self):
        m = self.m
        self.assertEqual({r["name"] for r in m.pieces()}, set(m.s["base"]))
        for name in sorted(m.s["base"]):
            with self.subTest(piece=name):
                before = m.show(name)
                m.define(name, before + "\nWALKED = 'yes'\n")
                self.assertEqual(m.piece(name).WALKED, "yes")
                if name == "loader":
                    self.assertIs(type(m), m.piece("loader").Monolith)
                self.assertTrue(next(r for r in m.pieces() if r["name"] == name)["changed"])
                m.undo(name)
                self.assertEqual(m.show(name), before)
                self.assertFalse(hasattr(m.piece(name), "WALKED"))
                self.assertFalse((self.home / "pieces" / (name + ".py")).exists())

    def test_loader_and_loop_change_live(self):
        m = self.m
        m.edit("loader", "    def show(self, name):", "    def extra(self):\n        return 7\n\n    def show(self, name):")
        self.assertEqual(m.extra(), 7)
        m.undo("loader")
        self.assertFalse(hasattr(m, "extra"))
        code = "m.edit('loop_step', '    message = reply(agent)', \"    m.s['new_loop'] = True\\n    message = reply(agent)\")"
        _, tries = self.play(py(code), "ok")
        self.assertTrue(tries[0]["ok"], tries[0]["output"])
        self.assertTrue(m.s["new_loop"])

    def test_raising_change_rolls_back(self):
        m = self.m
        m.edit("loop_step", "    message = reply(agent)",
               "    if not m.checking():\n        raise RuntimeError('boom')\n    message = reply(agent)")
        agent, _ = self.play("fine")
        self.assertEqual([("boom" in i["text"]) for i in agent["items"] if i["kind"] == "notice"], [True])
        self.assertEqual([i["text"] for i in agent["items"] if i["kind"] == "text"], ["fine"])
        self.assertFalse(any(r["changed"] for r in m.pieces()))

    def test_undo_and_remove_in_the_shell(self):
        self.m.define("fetch", "def fetch():\n    return 1\n")
        self.assertIn("`mono remove fetch` removes it", self.mono("undo", "fetch").stdout)
        self.assertIn("`mono undo fetch` brings it back", self.mono("remove", "fetch").stdout)
        self.assertNotIn("fetch", self.mono("pieces").stdout)
        self.mono("undo", "fetch")
        self.assertIn("fetch", self.mono("pieces").stdout)

    def test_undo_keeps_everything(self):
        m = self.m
        for number in (1, 2, 3):
            m.define("fetch", f"def fetch(x):\n    return {number}\n")
        m.undo("fetch"), m.undo("fetch")
        self.assertIn("no earlier version", m.undo("fetch"))
        self.assertEqual(m.fetch(0), 1)
        kept = sorted((self.home / "history" / "fetch").glob("undone-*.py"))
        self.assertEqual([path.read_text()[-2] for path in kept], ["3", "2"])
        m.remove("fetch"), m.undo("fetch")
        self.assertEqual(m.fetch(0), 1)
        agent, tries = self.play(py("m.edit('status', 'def status', 'x = 1\\ndef status')"), py("1 / 0"), "ok")
        self.assertIn("Monolith changed: status. /undo status", str([i for i in agent["items"] if i["kind"] == "notice"]))
        m.define("python", m.show("python") + "\n")
        self.play(py("1 / 0"), py("raise SystemExit"), "ok")  # the agent's mistake, not that of the changed piece
        self.assertTrue(next(row for row in m.pieces() if row["name"] == "python")["changed"])

    def test_broken_changes_are_refused(self):
        m = self.m
        for name, source, reason in [("turn", "def turn(:", "SyntaxError"), ("turn", "x = 1", "must define"),
                                     ("sh", "TOOL = True\ndef sh(c):\n    return 1\n", "self-check"),
                                     ("new", "def new(): pass\ndef check(m): assert 0, 'no good'", "no good")]:
            with self.assertRaises(Exception) as caught:
                m.define(name, source)
            self.assertIn(reason, str(caught.exception))
        _, tries = self.play(py("m.edit('loop_step', '    message = reply(agent)', '    message = reply(agent, tax)')"), "ok")
        self.assertEqual(tries[0]["result"], "name 'tax' is not defined")
        self.assertFalse(any(r["changed"] for r in m.pieces()))

    def test_edits_that_need_each_other_go_live_as_one(self):
        m, before = self.m, self.m.show("loop_step")
        call = "    message = reply(agent)", "    message = said(agent)"
        name = "def loop_step(agent):", "def said(agent):\n    m.s['said'] = True\n    return reply(agent)\n\n\ndef loop_step(agent):"
        with self.assertRaisesRegex(Exception, "name 'said' is not defined"):
            m.edit("loop_step", *call)
        self.assertIn("is live", m.edit("loop_step", *call, *name))
        self.assertEqual(len(m.history("loop_step")), 1)
        self.play("fine")
        self.assertTrue(m.s["said"])
        m.undo("loop_step")
        self.assertEqual((m.show("loop_step"), m.history("loop_step")), (before, []))

    def test_one_wrong_passage_changes_nothing(self):
        m, source = self.m, "def fetch():\n    return 1\n"
        m.define("fetch", source)
        for texts, why in ((("return 1", "return 2", "return 3", "return 4"), "occurs 0 times in fetch, it must be once: 'return 3'. Nothing was changed"),
                           (("return 1", "return 2", "return 1", "return 3"), "occurs 0 times in fetch, it must be once: 'return 1'. Nothing was changed"),
                           (("return 1", "return 2", "def"), "fetch was not changed: the last old text has no new one")):
            with self.subTest(texts=texts), self.assertRaisesRegex(Exception, re.escape(why)):
                m.edit("fetch", *texts)
            self.assertEqual((m.show("fetch"), m.history("fetch"), m.fetch()), (source, [], 1))
        m.edit("fetch", "return 1", "return 2", "return 2", "return 3")  # the second passage is one that the first has made
        self.assertEqual((m.fetch(), len(m.history("fetch"))), (3, 1))

    def test_broken_store_still_starts(self):
        (self.home / "pieces").mkdir(parents=True)
        (self.home / "pieces" / "loader.py").write_text("def loader(m):\n    1 / 0\n")
        (self.home / "pieces" / "turn.py").write_text("def turn(:")
        self.play("x")
        self.server.steps = ["fine"]
        done = self.mono("run", "hi")
        self.assertEqual((done.returncode, done.stdout), (0, "fine\n"), done.stderr)
        self.assertIn("stored loader was skipped", done.stderr)
        self.assertIn("stored turn was skipped", done.stderr)
        for name in ("loader", "turn"):
            self.assertEqual(self.mono("--safe", "undo", name).returncode, 0)
        self.assertEqual(list((self.home / "pieces").iterdir()), [])

    def test_selfcheck_touches_nothing(self):
        Path("a.txt").write_text("mine")
        self.m.config({"model": "mine"})
        done = self.mono("--selfcheck")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual([p.name for p in Path().iterdir()], ["a.txt"])
        self.assertEqual((Path("a.txt").read_text(), self.m.config()["model"]), ("mine", "mine"))

    def test_tool_is_made_improved_and_kept(self):
        first = "def total(path):\n    '''Sum of a file.'''\n    raise ValueError('ERROR: [csv] ab12cd34: bad comma. Try x')"
        good = "def total(path, factor: int = 1):\n    '''Sum of a file.'''\n    return sum(map(int, read(path).split())) * factor"
        Path("n.txt").write_text("1 2 3")
        agent, tries = self.play(make("total", first), ("total", {"path": "n.txt"}), make("total", good),
                                 ("total", {"path": "n.txt", "factor": "2", "note": "twice"}), "12")
        self.assertEqual([(t["event"], t["version"], t["ok"]) for t in tries],
                         [("made", 1, True), ("used", 1, False), ("improved", 2, True), ("used", 2, True)])
        self.assertEqual(tries[1]["result"], "bad comma")
        self.assertEqual((tries[3]["call"], tries[3]["note"], tries[3]["result"]),
                         ('total("n.txt", factor=2)', "twice", "12"))
        self.assertTrue(tries[2]["change"])
        self.assertEqual(agent["items"][-1]["files"], [])
        self.m = boot(self.home)
        _, tries = self.play(("total", {"path": "n.txt"}), "6")
        self.assertEqual((tries[0]["result"], tries[0]["version"]), ("6", 2))
        offered = {t["function"]["name"]: t["function"] for t in self.server.requests[0]["tools"]}
        self.assertEqual(set(offered), {"make", "python", "total"})
        self.assertEqual(offered["total"]["parameters"]["required"], ["path"])

    def test_only_make_makes_tools_and_they_stay(self):
        code = ("import csv, urllib.parse\nBASE = 2\ndef rows(p):\n    with open(p) as file:\n        return list(csv.reader(file))\n"
                "def count(path):\n    return len(rows(path)) * BASE, urllib.parse.quote('a b')\ncount('one.csv')")
        Path("one.csv").write_text("a,b\n1,2\n")
        _, tries = self.play(py(code), py("count('one.csv')"), "ok")
        self.assertEqual(([t["event"] for t in tries], self.m.s["tools"]), (["ran", "ran"], []))
        agent, _ = self.play(py(code), make("count", "def count(path):\n    return len(rows(path)) * BASE, urllib.parse.quote('a b')"), "ok")
        self.m.new_agent()  # another chat begins, and nothing used the tool yet
        self.assertEqual(self.m.s["tools"], ["count"])
        self.assertEqual(boot(self.home).count("one.csv"), (4, "a%20b"))

    def kept(self, *steps, name="count", **more):
        """Play steps and then make(name); returns that try."""
        _, tries = self.play(*steps, keep(name), "ok", **more)
        return tries[-1]

    def test_code_that_ran_is_kept_as_it_is(self):
        code = ("import csv\nBASE = 2\n\n@staticmethod\ndef rows(p):\n    with open(p) as file:\n        return list(csv.reader(file))\n"
                "def count(path='one.csv'):\n    return len(rows(path)) * BASE  # as it was\ncount()")
        Path("one.csv").write_text("a,b\n1,2\n")
        made = self.kept(py(code))
        self.assertEqual((made["ok"], made["call"], made["event"]), (True, "count(path)", "made"), made["output"])
        self.assertEqual((made["code"], self.m.show("count").count("# as it was")), (self.m.show("count"), 1))
        with self.subTest("on the screen"):
            self.m.s["ui"] = {}
            self.assertEqual((self.m.piece("entry").written(made), made["change"]), ('make("count")', None))
        self.assertEqual(boot(self.home).count("one.csv"), 4)
        self.assertNotIn("code", self.server.requests[0]["tools"][0]["function"]["parameters"]["properties"])

    def test_kept_from_everywhere(self):
        """The ways in which models run it, and a run that failed after it."""
        body = "def count(x=1):\n    return size(x) + len(MON)"
        rest = "def size(n):\n    return n * 10\nMON = {m: i for i, m in enumerate('Jan Feb'.split(), 1)}\n"
        ways = {"two runs": [py(rest), py(body), py("count()")], "defined again": [py(rest + "def count(x):\n    return 0"), py(body)],
                "failed after it": [py(rest + body + "\n1 / 0")], "inside if": [py(rest + "if True:\n    " + body.replace("\n", "\n    "))],
                "exec into a dict": [py(f"ns = {{}}\nexec({rest + body!r}, ns)\nns['count']()")],
                "its own script": [py(f"write('job.py', {rest + body!r} + '\\nprint(count())')\nsh('python3 job.py')")],
                "imported from it": [py(f"write('job2.py', {rest + body!r})"), py("import sys\nsys.path.insert(0, '')\nfrom job2 import count\ncount()")]}
        for way, steps in ways.items():
            with self.subTest(way):
                made = self.kept(*steps)
                self.assertTrue(made["ok"], made["output"])
                for file in Path().glob("*.py"):
                    file.unlink()
                self.assertEqual(boot(self.home).count(3), 32)
                self.m.remove("count")

    def test_imports_constants_and_classes_come_along(self):
        code = ("import urllib.parse\nimport urllib.request\nimport datetime as dt, re\nfrom decimal import Decimal\nfrom functools import lru_cache\n"
                "CENT = Decimal('0.01')\nDATE = re.compile(r'(\\d+)', re.I)\nq = lambda x: x.quantize(CENT)\nclass Row:\n    a = 1\n    b = a + 1\n"
                "@lru_cache(None)\ndef even(n):\n    return n == 0 or odd(n - 1)\ndef odd(n):\n    return n != 0 and even(n - 1)\n"
                "def count(n, day=dt.date(2024, 1, 2), row=Row):\n    return str(q(Decimal(n))), DATE.match('7a')[1], even(4), row.b, day.year, urllib.parse.quote(' '), json.dumps(1)")
        made = self.kept(py(code))
        self.assertTrue(made["ok"], made["output"])
        self.assertEqual(boot(self.home).count("1.234"), ("1.23", "7", True, 2, 2024, "%20", "1"))

    def test_what_cannot_be_kept_is_said_exactly(self):
        Path("d.txt").write_text("7")
        for code, words in [("text = read('d.txt')\ndef count():\n    return text", "count uses text, which holds data of this chat"),
                            ("rows = []\nfor i in range(3):\n    n = i\ndef count():\n    return n", "count uses n, which holds data"),
                            ("D = {}\nfor k in 'ab':\n    D[k] = 1\ndef count():\n    return D", "D was changed after the line that made it"),
                            ("def count():\n    return nowhere", "nowhere, which is not defined"), ("async def count():\n    pass", "not async"),
                            ("write('own.py', 'def f(): pass')\nimport sys\nsys.path.insert(0, '')\nimport own\ndef count():\n    return own.f()", "own, which comes from own.py"),
                            ("def total(x):\n    return x", "These did: total. To keep one of them under this name, run count = total in python;"), ("1", "Put the whole work into def count(...)")]:
            with self.subTest(code):
                made = self.kept(py(code))
                self.assertFalse(made["ok"])
                self.assertIn(words, made["output"])
                self.assertEqual(self.m.s["tools"], [])

    def test_no_second_tool_for_one_job(self):
        _, tries = self.play(*make("count", "def count(x):\n    return str(x) + '_'"), keep("count"), keep("count_v2"), py("m.edit('count', '_', ' ')"), ("count", {"x": 1}), "ok")
        self.assertIn("what ran since then is not in it", tries[1]["output"])
        self.assertIn("There is count already", tries[2]["output"])
        self.assertEqual((tries[-1]["output"], self.m.s["tools"]), ("1", ["count"]))

    def test_a_better_version_is_defined_and_kept_again(self):
        _, tries = self.play(*make("count", "def count(x):\n    return x"), py("def count(x):\n    y = x + 1\n    return y"), keep("count"), keep("count"),
                             py("m.edit('count', 'x + 1', 'x + 2')"), keep("count"), ("count", {"x": 1}), "ok")
        self.assertEqual([(t["event"], t["ok"], t["version"]) for t in tries if t["made"] and t["event"] != "used"],
                         [("made", True, 1), ("improved", True, 2), ("improved", True, 2), ("improved", True, 3)])
        self.assertEqual([bool(t.get("same")) for t in tries[1:]], [False, False, True, False, False, False])
        self.assertIn("count is kept already as it is", tries[3]["output"])
        self.assertEqual((tries[-1]["result"], [r[1] for r in tries[5]["change"]]), ("3", [" ", "-", "+", " "]))
        made = self.kept(py("1"))  # another chat, where only a note says what is new
        self.assertEqual((made["ok"], made["same"], made["code"]), (True, True, self.m.show("count")))

    def test_renamed_files_are_no_loss(self):
        Path("in").mkdir()
        for i in range(12):
            Path(f"in/scan_{i}.txt").write_text(f"letter {i}\n")
        Path("in/p.jpg").write_bytes(b"\xff\xd8"), Path("gone.txt").write_text("x\n")
        code = ("import os, shutil\nfor i in range(4): os.rename(f'in/scan_{i}.txt', f'in/2024-{i}.txt')\nfor i in range(4, 8): shutil.move(f'{os.getcwd()}/in/scan_{i}.txt', f'in/2024-{i}.txt')\n"
                "os.remove('gone.txt'); os.rename('in/p.jpg', 'q.jpg')\nfor i in range(8, 10):\n    write(f'in/2024-{i}.txt', read(f'in/scan_{i}.txt')); os.remove(f'in/scan_{i}.txt')")
        agent, tries = self.play(py(code), py("sh('mv in/scan_10.txt in/2024-10.txt && mv in/scan_11.txt in/2024-11.txt')"), "ok")
        files = agent["items"][-1]["files"]
        self.assertEqual({(f["path"], f.get("from")) for f in files if f.get("word") == "renamed"},
                         {*((f"in/2024-{i}.txt", f"in/scan_{i}.txt") for i in range(12)), ("q.jpg", "in/p.jpg")})
        self.assertEqual([f["path"] for f in files if f.get("word") == "deleted"], ["gone.txt"], files)
        self.assertNotIn("+8", str([c["result"] for c in tries[0]["calls"]]))

    def test_a_tool_is_not_a_file_here(self):
        _, tries = self.play(*make("count", "def count(x):\n    return x"), py("open('home/pieces/count.py')"), "ok")
        self.assertIn("The code of your tool count is m.show('count').", tries[-1]["output"])

    def test_a_name_is_put_right_and_said(self):
        made = self.kept(py("def total(x=1):\n    return x + K\nK = 1"), py("count = total"))
        self.assertEqual((made["ok"], boot(self.home).count(4)), (True, 5), made["output"])
        made = self.kept(py("def part(x):\n    return x\ndef check(path='.'):\n    return part(read(path))\ncheck()"), name="check_all")
        self.assertIn("It is check, which ran, under this name", made["output"])
        self.assertEqual(type(boot(self.home).check_all()), list)
        for name, asked in (("dive_log_to_csv", "dive-log-to-csv"), ("_3d", "3d"), ("sum_up", " sum up ")):
            made = self.kept(py(f"def {name}(x=1):\n    return x"), name=asked)
            self.assertEqual((made["ok"], made["tool"]), (True, name), made["output"])
        self.assertIn("dive_log_to_csv(x=1) is ready", self.kept(py("def dive_log_to_csv(x=1):\n    return 2"), name="dive-log-to-csv")["output"].replace("version 2", "ready"))

    def test_a_loop_that_never_ends(self):
        self.play("x")
        self.m.config({"patience": 1})
        spin = "def spin(n):\n    while n < 5:\n        pass\n"
        _, tries = self.play(py(spin + "spin(9)\nspin(1)"), keep("spin"), ("spin", {"n": 1}), py("try:\n    spin(1)\nexcept Exception:\n    pass"),
                             py("import time\ntime.sleep(2.5)\nsh('sleep 2')\n'waited'"), py(
                                 "import time\nend = time.monotonic() + 2.5\nwhile time.monotonic() < end:\n    sum(range(200000)); print('.')\n'told'"), "ok")
        self.assertEqual([t["ok"] for t in tries], [False, True, False, False, True, True], [t["output"] for t in tries])
        for number in (0, 2, 3):
            self.assertRegex(tries[number]["output"], r"line [23], in spin\n")
            self.assertEqual(tries[number]["result"], "stopped, it did not come to an end")
        self.m.s["screen"] = True  # there <Esc> does it, and nothing else
        self.addCleanup(self.m.s.update, screen=False)
        self.assertLess(self.stopped_after(py("while True: pass"), lambda a: a["items"] and time.monotonic() - a["started"] > 2.5), 2.5)
        self.assertEqual(self.m.s["agent"]["items"][-2]["result"], "stopped")

    def test_nothing_is_refused_for_the_sake_of_a_tool(self):
        runs = [py(f"sh('python3 -c \"import sys; sys.exit(1)\" --client {c}')\nopen('f', 'w').write('{c}')") for c in "abcdefg"]
        _, tries = self.play(*runs, "answer")
        self.assertNotIn("Not run", "".join(t["output"] for t in tries))
        self.assertEqual((len(tries), len(self.server.requests), self.server.steps, open("f").read()), (7, 8, [], "g"))

    def test_names_that_would_break_the_program(self):
        """Also a store that already holds such tools starts, and works."""
        _, tries = self.play(*[make(name, f"def {name}(x=0):\n    return 'mine'") for name in ("open", "list", "m", "sh")],
                             make("json", "async def json(x):\n    return x"), "ok")
        self.assertFalse(any(t["ok"] for t in tries))
        for name in ("open", "str", "len", "print", "list"):
            path = self.home / "pieces" / (name + ".py")
            path.parent.mkdir(exist_ok=True)
            path.write_text(f"def {name}(*a, **k):\n    raise ValueError('mine')\n")
        self.server.steps = [py("sh('echo hi')"), "fine"]
        done = self.mono("run", "hi")
        self.assertEqual((done.returncode, done.stdout), (0, "fine\n"), done.stderr)
        self.assertIn("no earlier version", self.mono("undo", "len").stdout)

    def test_an_answer_that_broke_off(self):
        for steps, code, words in [((("cut", "The answer is 4"),), 1, "This answer is cut off: the connection"),
                                   ((("length", "The files are a,"),), 1, "length limit"), ((py("1"), ("cut", ""), "whole"), 0, "Trying again")]:
            self.play("x")
            self.server.steps = list(steps)
            done = self.mono("run", "go")
            self.assertEqual(done.returncode, code, done.stderr)
            self.assertIn(words, done.stderr)

    def test_what_may_pass_is_tried_again(self):
        busy, clock = {"error": {"message": "Loading model"}, "code": 503}, time.monotonic
        agent, _ = self.play(busy, busy, "hello")
        self.assertEqual([i["kind"] for i in agent["items"]], ["user", "notice", "thought", "text", "done"])
        self.assertRegex(agent["items"][1]["text"], "503: Loading model. It went on after [6-9] seconds")
        self.assertFalse(agent["failed"])
        self.server.steps = [busy]
        self.m.send("again", agent)
        while "Trying again in" not in str(agent["items"][-1]):
            time.sleep(0.02)
        begun = clock()
        self.m.stop(agent)
        while agent["busy"]:
            time.sleep(0.02)
        self.assertLess(clock() - begun, 1.5)
        self.assertTrue(agent["items"][-1]["stopped"])
        asked = len(self.server.requests)
        self.play({"error": {"message": "bad key"}, "code": 401})
        self.assertEqual((asked, len(self.server.requests)), (4, 1))

    def test_a_limit_for_each_minute(self):
        """Two chats at once on one key: the server takes one request in two seconds, and says how long to wait."""
        self.play("x")
        lock, state, refused = threading.Lock(), {"until": 0.0}, []

        def limited(answer):
            def step(handler):
                with lock:
                    free = time.monotonic() >= state["until"]
                    if free:
                        state["until"] = time.monotonic() + 1.5
                    else:
                        self.server.steps.insert(0, step)
                        refused.append(1)
                if free:
                    return rows({"choices": [{"delta": {"content": answer}}]})(handler)
                text = json.dumps({"error": "Too many tokens consumed for API key. Tokens per Minute (actual/limit): 207366/200000."})
                handler.send_response(429)
                handler.send_header("Retry-After", "2")
                handler.send_header("Content-Length", str(len(text)))
                handler.end_headers()
                handler.wfile.write(text.encode())
            return step
        self.server.steps = [limited("one"), limited("one")]
        done = []
        both = [threading.Thread(target=lambda: done.append(self.mono("run", "go"))) for _ in range(2)]
        [t.start() for t in both], [t.join() for t in both]
        self.assertEqual([(d.returncode, d.stdout) for d in done], [(0, "one\n")] * 2)
        said = "".join(d.stderr for d in done)
        self.assertRegex(said, r"^! Too many requests for the moment\. Trying again in [12] seconds\.\n$")
        self.assertTrue(refused)
        self.assertNotIn("shortened", said)
        self.server.steps, agent = [limited("three")], self.m.new_agent()
        state["until"] = time.monotonic() + 1
        self.m.turn(agent, "go")
        self.assertRegex([i["text"] for i in agent["items"] if i["kind"] == "notice"][0], r"moment\. It went on after [23] seconds")

    def test_settings_are_never_lost(self):
        self.play("x")
        old = self.m.config()
        _, tries = self.play(py("m.config({'model': 'check', 'models': {'check': {'base_url': 'http://check/v1', 'model': 'c'}}})"),
                             py("m.config({'models': None})"), py("m.config({'models': {'f': None}})"), py("m.config({'model': ''})"), "ok")
        self.assertEqual([t["ok"] for t in tries], [False] * 4)
        now = self.m.config()
        self.assertEqual((now["model"], list(now["models"])), ("local/f", ["f"]))
        _, tries = self.play(py("m.config({'models': {'b': {'base_url': 'http://b/v1', 'model': 'b'}}, 'patience': 9})"), py("m.config({'models': {}})"),
                             py("m.set_model('b')"), "ok")
        self.assertEqual([t["ok"] for t in tries], [True] * 3)
        now = self.m.config()
        self.assertEqual((now["model"], sorted(now["models"]), now["patience"]), ("b/b", ["b", "f"], 9))
        self.assertEqual(json.loads((self.home / "config.json.last").read_text())["model"], "f")
        self.assertEqual(set(old["models"]), {"f"})

    def test_the_agent_can_quit(self):
        self.play("x")
        self.server.steps = [py("print('bye')\nquit()"), "never"]
        done = self.mono("run", "turn yourself off")
        self.assertEqual((done.returncode, len(self.server.steps)), (0, 1), done.stderr)
        last = max((self.home / "sessions").glob("*.jsonl"), key=lambda p: p.stat().st_mtime).read_text()
        self.assertIn('"kind": "done"', last)
        self.assertIn("bye", last)
        self.server.steps = ["here"]
        self.assertEqual(self.mono("run", "again").stdout, "here\n")

    def test_a_cut_answer_is_told_once(self):
        agent, _ = self.play(("length", "The files are a,"))
        self.play("b", agent=agent), self.play("c", agent=agent)
        self.assertEqual(json.dumps(self.server.requests[-1]["messages"]).count("Your last answer was cut off"), 1)

    def test_settings_of_the_model(self):
        self.play("x")
        self.m.config({"models": {"f": {**self.m.config()["models"]["f"], "context": 8000, "temperature": 0.2, "max_tokens": 700}}})
        self.m.s["limits"].clear()
        self.server.steps, agent = [py("print('x' * 11000)"), "ok"], self.m.new_agent()
        self.m.turn(agent, "go")
        sent = self.server.requests[-1]
        self.assertEqual((sent["temperature"], sent["max_tokens"], "context" in sent), (0.2, 700, False))
        self.assertLess(len(sent["messages"][-1]["content"]), 3400)
        self.assertEqual(len(agent["items"][2]["output"]), 11000)

    def test_every_call_gets_its_result(self):
        agent, _ = self.play(make("hello", "def hello(x):\n    return x"), ("hello", {"x": 1}), "ok")
        self.m.s["live"]["attempt"]["fitted"] = lambda *a: 1 / 0
        for old in ("[]", '{"hello": {"worked": {}, "failed": {"reason": "no"}}}'):  # an older version left it: nobody reads it
            (self.home / "tools.json").write_text(old)
            self.play(("hello", {"x": 1}), "ok", agent=agent)
        calls = [c["id"] for x in agent["messages"] for c in x.get("tool_calls", [])]
        self.assertEqual(len(calls), len([x for x in agent["messages"] if x["role"] == "tool"]))
        self.assertIn("Not run: ZeroDivisionError", agent["messages"][-2]["content"])

    def test_a_chat_that_cannot_be_saved(self):
        self.play("x")
        for path in (self.home / "sessions").iterdir():
            path.unlink()
        (self.home / "sessions").rmdir()
        (self.home / "sessions").write_text("a file")
        done = self.mono("run", "go")
        self.assertEqual(done.returncode, 1)
        self.assertIn("could not be saved", done.stderr)

    def test_what_the_user_said_is_saved_first(self):
        self.play("x")
        self.server.steps = [py("write('partial.txt', 'x')\nsh('sleep 30')")]
        env = {**os.environ, "MONOLITH_HOME": str(self.home), "PYTHONPATH": str(ROOT)}
        process = subprocess.Popen([sys.executable, "-m", "monolith", "run", "please do the long thing"], env=env,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        while not Path("partial.txt").exists():
            time.sleep(0.05)
        process.kill(), process.wait()
        self.assertEqual(self.m.sessions()[0]["title"], "please do the long thing")
        self.assertEqual({path.stat().st_mode & 0o777 for path in (self.home / "sessions").iterdir()}, {0o600})

    def test_two_programs_on_one_store(self):
        other = boot(self.home)
        self.play(make("conv", "def conv(x):\n    return 1"), "ok")
        other.new_agent()
        other.define("conv", "def conv(x):\n    return 2\n")
        self.assertIn("return 1", other.history("conv")[-1].read_text())
        self.assertIn("return 2", (self.home / "pieces" / "conv.py").read_text())

    def test_safe_mode_keeps_what_is_stored(self):
        self.m.define("fetch", "def fetch(x):\n    return 'old'\n")
        old, sys.argv = sys.argv, ["mono", "run", "--safe"]
        try:
            path = ROOT / "monolith" / "pieces" / "loader.py"
            safe = type("M", (), {})()
            safe.s = {"home": self.home.resolve(), "shipped": path.parent}
            exec(compile(path.read_text(), str(path), "exec"), space := {"m": safe})
            space["loader"](safe)
        finally:
            sys.argv, sys.excepthook = old, sys.__excepthook__
        self.assertEqual(safe.s["tools"], [])
        safe.define("fetch", "def fetch(x):\n    return 'new'\n")
        safe.undo("fetch")
        self.assertIn("'old'", (self.home / "pieces" / "fetch.py").read_text())

    def test_config_mistakes_are_named(self):
        self.play("x")
        good = self.m.config()
        for models, model, words in [({"a": {"model": "f"}}, "a", 'no "base_url"'), (["a"], "a", "must look like"),
                                     (good["models"], "nope", "There are: local/f"),
                                     ({"a": {**good["models"]["f"], "context": "128k"}}, "a", "must be a number")]:
            (self.home / "config.json").write_text(json.dumps({"model": model, "models": models}))
            done = self.mono("run", "go")
            self.assertEqual((done.returncode, words in done.stderr), (1, True), done.stderr)
        (self.home / "config.json").write_text("{")
        done = self.mono("run", "go")
        self.assertIn("not valid JSON", done.stdout)
        self.assertNotIn("--safe", done.stdout)
        for words in (["--resume", "2020-nothere", "run", "go"], ["run", "--resume", "2020-nothere", "go"], ["--resume", "nope"]):
            (self.home / "config.json").write_text(json.dumps(good))
            self.assertIn("There is no session", self.mono(*words).stdout)

    def said(self, name="total"):
        """The description of a tool as the last request sent it."""
        return next(t["function"]["description"] for t in self.server.requests[-1]["tools"] if t["function"]["name"] == name)

    def test_a_path_of_the_job_is_told(self):
        Path("bank").mkdir(), Path("bank/x.csv").write_text("1")
        cases = {f"read('{os.getcwd()}/bank/x.csv')": True, "read('bank/x.csv')": True, "read('bank' + '/x.csv')": True,
                 "write('out.csv', '1')": False, "'%Y-%m'": False, "read('/etc/hosts')": False}
        _, tries = self.play(*[make("job", f"def job(a=1):\n    '''Reads bank/x.csv.'''\n    return {code}") for code in cases],
                             make("job", "def job(folder='bank'):\n    return read(folder)"), "ok", text="sum bank/x.csv in bank to out.csv")
        self.assertTrue(all(t["ok"] for t in tries), [t["output"] for t in tries])
        self.assertEqual(["make it a parameter" in t["output"] for t in tries], [*cases.values(), False])

    def test_tools_look_like_functions(self):
        code = ("import inspect\nprint(inspect.getsource(total), inspect.signature(sh), total.__doc__)\nhelp(total)\n"
                "import m as again\nassert again is m")
        _, tries = self.play(make("total", "def total(path):\n    '''Sum of it.'''\n    return 1"), py(code), "ok")
        self.assertTrue(tries[1]["ok"], tries[1]["output"])
        self.assertIn("def total(path):", tries[1]["output"])
        self.assertIn("(command, timeout=120, cwd=None)", tries[1]["output"])

    def test_time(self):
        _, tries = self.play(py("sh('sleep 1.2')\nread('.')"), "ok")
        self.assertTrue(1.1 < tries[0]["calls"][0]["seconds"] <= tries[0]["seconds"] < 4, tries[0])

    def test_failures_are_seen(self):
        for command, words in [("python3 -c 'print(\"ERROR: [tube] sw01xyz: Sign in. Use --cookies\")'", "Sign in"),
                               ("false | cat", "exit 1"), ("python3 -c 'print(\"fatal: no repo\")'", "no repo")]:
            _, tries = self.play(py(f"sh({command!r})"), "ok")
            self.assertEqual((tries[0]["ok"], tries[0]["result"]), (False, words))
        code = "r = sh('echo 12 files copied; exit 3')\nr.%s"
        _, tries = self.play(py(code % "ok"), py(code % "code"), py(code % "upper()"), py("print('\\n'.join(map(str, range(30000))))"), "ok")
        self.assertEqual([(t["ok"], t["result"]) for t in tries[:3]], [(False, "exit 3: 12 files copied")] * 2 + [(True, "12 FILES COPIED")])
        self.assertEqual(self.m.mention(tries[3])[0], "30000 lines, the middle was left out")
        for command in ("yes | head -1", "grep nothing /etc/hosts", "echo fine 2>&1"):
            self.assertTrue(self.m.sh(command).ok, command)

    def test_guard(self):
        """The programs are harmless fakes, first on PATH, and leave a mark if they run."""
        fakes, mark, old = Path("../bin").resolve(), Path("../ran").resolve(), os.environ["PATH"]
        fakes.mkdir()
        for name in ("rm", "pip", "sudo", "brew", "yt-dlp", "sleep"):
            (fakes / name).write_text(f"#!/bin/sh\necho {name} >> '{mark}'\n")
            (fakes / name).chmod(0o755)
        os.environ["PATH"] = f"{fakes}:{old}"
        self.addCleanup(os.environ.update, PATH=old)
        self.m.piece("watch").install()
        self.m.s["temp"] = os.getcwd()
        (fakes.parent / "other").mkdir()
        ways = ["import subprocess\nsubprocess.run({!r}, shell=True)", "import os\nos.system({!r})",
                "import os\nos.popen({!r}).read()", "sh({!r})",
                "import os, sys\nos.posix_spawn('/bin/sh', ['/bin/sh', '-c', {!r}], os.environ)",
                "import subprocess\nsubprocess.run({!r}.split())",
                "import threading, subprocess\nt = threading.Thread(target=lambda: subprocess.run({!r}, shell=True))\n"
                "t.start(); t.join()"]
        for command in ["pip install x", "yt-dlp --cookies-from-browser chrome u", "sudo ls", "brew upgrade y",
                        f"rm -rf {fakes.parent}/other", "sleep 9 &"]:
            for way in ways:
                if command.endswith("&") and "split" in way:
                    continue
                with self.subTest(command=command, way=way):
                    _, tries = self.play(py(way.format(command)), "ok")
                    ran = mark.exists()
                    mark.unlink(missing_ok=True)
                    self.assertFalse(ran, tries[0]["output"])
                    if "threading" not in way:
                        self.assertIn("did not allow", tries[0]["output"])
        for command in ("echo a && echo b", "echo 'x & y' 2>&1", "rm -f zz", "echo pip; echo install"):
            _, tries = self.play(py(f"sh({command!r})"), "ok")
            self.assertTrue(tries[0]["ok"], tries[0]["output"])
        self.assertEqual(mark.read_text(), "rm\n")

    def test_deleting_outside_the_folder(self):
        """Every program that could do harm is a fake, and every path is in the temporary folder of the test."""
        base = Path("..").resolve()
        work, out, home = base / "work", base / "out", base / "user"
        for folder in (base / "bin", out / "sub", home, work / "sub", work / "repo" / ".git", base / "temp", base / "other"):
            folder.mkdir(parents=True)
        for file in (out / "old.txt", out / "x", home / "x", work / "sub" / "x", work / "x", base / "temp" / "before", base / "x",
                     base / "other" / "audio_t1", base / "other" / "audio_t2"):
            file.write_text("keep")
        for name in ("rm", "rmdir", "mv", "cp", "truncate", "rsync", "git", "find", "xargs", "python3", "perl", "unlink",
                     "sudo", "env", "tee"):
            (base / "bin" / name).write_text("#!/bin/sh\nexit 0\n")
            (base / "bin" / name).chmod(0o755)
        os.environ.update(PATH=f"{base / 'bin'}:{os.environ['PATH']}", HOME=str(home))
        self.m.piece("watch").install()
        self.m.s["temp"] = str(base / "temp")
        agent = self.m.new_agent()

        def asked(code):
            said = self.m.attempt(agent, "python", {"code": code, "note": "x"})
            self.assertNotIn("Not run", said)
            return "did not allow" in said

        ask = [f"cd {base}/other && rm -f audio_t*", f"cd {out} && rm x", f"cd {out}; rm x", f"pushd {out} && rm x", f"(cd {out}; rm x)",
               f"cd {out}/sub && rm ../x", "cd .. && rm -rf out", "cd sub && rm ../../out/x", f"X={out}; cd \"$X\" && rm x",
               "cd \"$NOWHERE\" && rm x", "rm \"$NOWHERE/x\"", "rm $(cat list)", "rm `cat list`", "rm ~/x", "rm $HOME/x",
               "rm \"${HOME}/x\"", "cd && rm x", "cat list | xargs rm", f"ls {out}/* | xargs rm", f"find {out} -name '*.txt' -delete",
               f"find {out} -exec rm {{}} +", f"find . -name x -exec mv {{}} {out}/ \\;", f"ls x | xargs -I% cp % {out}", "while read f; do rm \"$f\"; done < list", f"eval \"rm {out}/x\"", "eval \"$NOWHERE\"", f"sh -c 'rm {out}/x'",
               "bash -c \"$NOWHERE\"", f"python3 -c 'import os; os.remove(\"{out}/x\")'", f"perl -e 'unlink \"{out}/x\"'", "python3 -c 'import os; os.remove(name)'",
               f"python3 - <<'A'\nimport shutil\nshutil.rmtree('{out}')\nA", "cd \"$NOWHERE\" && cd sub && rm x", f"cat > a <<'A'\n# don't (\nA\nrm {out}/x",
               f"echo \"it's\" # don't\nrm {out}/x", f"rm {out}/x&", f"mv {out}/x .", f"mv x {out}/", f"echo hi > {out}/x", f"cd {out} && echo hi > x",
               f"truncate -s 0 {out}/x", f"rsync -a --delete sub/ {out}/", f"cd {out} && git clean -fd", "git clean -fd ; cd .. && "
               "git clean -xfd", f"git -C {out} reset --hard", f"for f in x y; do rm {out}/$f; done", f"command rm {out}/x",
               f"env A=1 rm {out}/x", f"/bin/rm {out}/x", f"\\rm {out}/x", f"rm -- {out}/x", f"rm '{out}/x'",
               f"true && if true; then rm {out}/x; fi", f"cp x {out}/x", f"rm {out}/{{x,y}}", f"cat a; cd {self.home}/.. && rm x",
               "rm {x,../out/x}", f"open a; rm {out}/x"]
        quiet = ["rm x", "rm -rf sub/*", "cd sub && rm x", "cd sub; rm x", "(cd sub && rm x); rm x", f"cd {out} && ls",
                 f"cat {out}/x", f"cd {out} && cat x && cd {work} && rm x", f"rm {work}/x", "rm \"$PWD/x\"", "mv x y",
                 "echo hi > new.txt", "echo hi > x", f"echo hi >> {out}/x", f"ls {out} > list.txt 2>&1", "ls 2> /dev/null",
                 "for f in *.tmp; do rm \"$f\"; done", "X=sub; rm $X/x", f"echo 'rm {out}/x'", f"echo hi # rm {out}/x",
                 "find . -name x", "ls | xargs echo", "bash -c 'echo hi'", "python3 -c 'print(1)'", "cd repo && git clean -fd",
                 "cd repo && git reset --hard", "git status", f"git -C {out} log", f"rm {base}/temp/before", f"rm -f {out}/nothing", "rm {x,y}", "rm sub/f{1..3}", f"mkdir {out}/new", f"cp x {out}/new",
                 "T=$(mktemp -d) && rm -rf \"$T\"", f"cp {out}/x .", f"rsync -a {out}/ sub/", "truncate -s 0 x",
                 "cat <<'A'\nrm ~/x\nA", "cd sub && rm ../x", "cd $(mktemp -d) && rm x",
                 "D=$(mktemp -d); cd \"$D\"; rm -rf x; echo done", "ls | xargs rm", "ls -t *.log | tail -n +6 | xargs rm -f",
                 "find . -name '*.pyc' -delete", "find . -exec rm {} +", "find sub -name '*.t' -print0 | xargs -0 rm", "for f in $(find . -name '*.t'); do rm \"$f\"; done",
                 "find . -name '*.t' | while read f; do mv \"$f\" \"${f%.t}.u\"; done", "for i in $(seq 3); do rm -f f$i; done", "mv x \"$(date +%F)-x\"",
                 "eval \"rm x\"", "sh -c 'rm x'", "cd sub && ls && cd - && rm x", "python3 -c 'import os; os.remove(\"x\")'", "perl -e 'unlink \"x\"'",
                 "python3 - <<'A'\nimport shutil\nshutil.rmtree('x')\nA", "git commit -m \"$(cat <<'A'\nIt's gone (rm ~/x)\nA\n)\""]
        for wanted, commands in ((True, ask), (False, quiet)):
            for command in commands:
                with self.subTest(command=command):
                    self.assertEqual(asked(f"sh({command!r})"), wanted)
        for wanted, code in [
                (True, f"sh('rm x', cwd={str(out)!r})"), (False, "sh('rm x', cwd='sub')"),
                (True, f"import subprocess\nsubprocess.run(['rm', 'x'], cwd={str(out)!r})"),
                (False, "import subprocess\nsubprocess.run(['rm', 'a b'], cwd='sub')"),
                (True, f"import subprocess\nsubprocess.run('rm x', shell=True, cwd={str(out)!r})"),
                (True, f"import os\nos.chdir({str(out)!r})\ntry:\n    sh('rm x')\nfinally:\n    os.chdir({str(work)!r})"),
                (True, f"import os\nos.system('cd {out} && rm x')")]:
            with self.subTest(code=code):
                self.assertEqual(asked(code), wanted)
        self.assertEqual([p.read_text() for p in (out / "old.txt", home / "x", base / "temp" / "before")], ["keep"] * 3)
        self.assertEqual((out / "x").read_text(), "keephi\n")
        texts = []
        self.m.s["live"]["ask"]["wait"] = lambda question, known: texts.append(question["text"])
        asked(f"sh('cd {base}/other && rm -f audio_t*')"), asked("sh('cat list | xargs rm')")
        self.assertTrue(texts[0].startswith(f"Delete 2 files in {base}/other?\n"))
        self.assertIn("cannot be told beforehand", texts[1])

    def asking(self, answer=lambda text: True):
        """An agent in work/, a folder out/ with files, and the list of the questions it asks."""
        out, texts = Path("../out").resolve(), []
        (out / "deep").mkdir(parents=True)
        for name in ("a", "b", "c", "deep/d"):
            (out / name).write_text("keep")
        self.m.piece("watch").install()
        self.m.s["screen"], self.m.s["log"] = True, Path("../log").resolve()
        self.m.s["log"].write_text("")

        def user():
            while True:
                found = (self.m.s["agent"] or {}).get("question")
                if found and "answer" not in found:
                    texts.append(found["text"].partition("\nThe agent's reason: x\nYes counts ")[0])
                    self.m.answer(answer(texts[-1]))
                time.sleep(0.005)
        threading.Thread(target=user, daemon=True).start()
        agent = self.m.new_agent()

        def run(code):
            texts.clear()
            agent.update(touched={}, named={})
            said = self.m.attempt(agent, "python", {"code": f"import os, shutil, tempfile, threading\n"
                                                    f"from pathlib import Path\nOUT = {str(out)!r}\n" + code, "note": "x"})
            return said, list(texts)
        return out, agent, run

    def test_python_asks_before_it_changes_files_outside(self):
        out, agent, run = self.asking(lambda text: False)
        for code, verb in [("os.remove(OUT + '/a')", "Delete a in"), ("Path(OUT, 'a').unlink()", "Delete a in"),
                           ("os.rename(OUT + '/a', OUT + '/z')", "Move away a in"), ("os.truncate(OUT + '/a', 0)", "Overwrite a in"),
                           ("shutil.rmtree(OUT)", "Delete the folder"), ("shutil.move(OUT + '/a', 'here')", "Move away a in"),
                           ("open(OUT + '/a', 'w')", "Overwrite a in"), ("Path(OUT, 'a').write_text('')", "Overwrite a in"),
                           ("open('n', 'w').close()\nos.replace('n', OUT + '/a')", "Overwrite a in"), ("write(OUT + '/a', '')", "Overwrite a in"),
                           ("os.chdir(OUT)\ntry:\n    os.remove('a')\nfinally:\n    os.chdir('../work')", "Delete a in"),
                           ("t = threading.Thread(target=lambda: os.remove(OUT + '/a'))\nt.start(); t.join()", "Delete a in")]:
            with self.subTest(code=code):
                agent["allowed"].clear()
                said, texts = run(code)
                self.assertEqual(len(texts), 1, said)
                self.assertTrue(texts[0].startswith(verb), texts)
                self.assertIn(str(out), texts[0])
        self.assertEqual([(out / name).read_text() for name in ("a", "b", "c", "deep/d")], ["keep"] * 4)

    def test_an_import_may_write_its_bytecode(self):
        out, agent, run = self.asking(lambda text: False)
        kept = sys.path[:], sys.dont_write_bytecode, sys.pycache_prefix
        sys.path.insert(0, str(out))
        sys.dont_write_bytecode, sys.pycache_prefix = False, None

        def back():
            sys.path[:], sys.dont_write_bytecode, sys.pycache_prefix = kept
            for name in ("fresh_quiet", "fresh_harmful"):
                sys.modules.pop(name, None)
        self.addCleanup(back)
        (out / "fresh_quiet.py").write_text("X = 7\n")
        (out / "fresh_harmful.py").write_text(f"import os\nos.remove({str(out / 'a')!r})\n")
        (out / "z.pyc").write_text("keep")
        (out / "__pycache__").mkdir()  # as after an earlier import from this folder
        said, texts = run("import fresh_quiet\nprint(fresh_quiet.X)")
        self.assertEqual(texts, [], said)
        self.assertIn("7", said)
        cached = list((out / "__pycache__").iterdir())
        self.assertEqual([(file.name.split(".")[0], file.suffix) for file in cached], [("fresh_quiet", ".pyc")])
        for code, verb in [(f"os.replace({str(cached[0])!r}, 'here.pyc')", "Move away"), (f"os.remove({str(cached[0])!r})", "Delete"),
                           ("import importlib._bootstrap_external as e\ne._write_atomic(OUT + '/z.pyc', b'')", "Overwrite z.pyc"),
                           ("import fresh_harmful", "Delete a in")]:
            with self.subTest(code=code):
                agent["allowed"].clear()
                said, texts = run(code)
                self.assertEqual(len(texts), 1, said)
                self.assertTrue(texts[0].startswith(verb), texts)
        self.assertTrue(cached[0].exists() and (out / "a").exists())
        self.assertEqual((out / "z.pyc").read_text(), "keep")

    def test_an_answer_counts_for_its_folder_and_kind(self):
        out, agent, run = self.asking(lambda text: not text.startswith("Overwrite"))
        self.assertEqual(run("os.remove(OUT + '/a')\nos.remove(OUT + '/b')")[1], [f"Delete a in {out}?"])
        self.assertEqual(run("sh('rm -f ' + OUT + '/c')")[1], [])
        self.assertFalse((out / "c").exists())
        said, texts = run("os.remove(OUT + '/deep/d')")
        self.assertEqual(texts, [f"Delete d in {out}/deep?"])
        (out / "deep" / "e").write_text("keep")
        for expected in (1, 0):
            said, texts = run("open(OUT + '/deep/e', 'w')")
            self.assertEqual(len(texts), expected)
            self.assertIn("did not allow", said)
        self.assertEqual(run("shutil.rmtree(OUT)")[1], [f"Delete the folder {out} with everything in it?"])
        self.assertFalse(out.exists())
        out.mkdir()
        for name in "abcdef":
            (out / name).mkdir()
            (out / name / "f").write_text("x")
        agent["allowed"].clear()
        code = ("ts = [threading.Thread(target=os.remove, args=(f'{OUT}/{n}/f',)) for n in 'abcdef']\n"
                "[t.start() for t in ts]\n[t.join() for t in ts]")
        self.assertEqual(len(run(code)[1]), 6)
        self.assertNotIn("asking", self.m.s)

    def test_an_answer_ends_with_the_turn(self):
        out, agent, run = self.asking()
        self.server = FakeServer()
        delete = lambda name: ("python", {"code": f"import os\nos.remove({str(out / name)!r})", "note": "clean up"})
        asked, wait = [], self.m.piece("ask").wait
        self.m.s["live"]["ask"]["wait"] = lambda question, known: wait(question, lambda: (
            None if known() is not None else asked.append(question["text"])) or known())
        agent, _ = self.play(delete("a"), delete("b"), "ok")
        self.assertEqual(set(asked), {f"Delete a in {out}?\nThe agent's reason: clean up\n"
                                      "Yes counts until your next message, also for more of this in that folder."})
        asked.clear()
        self.play(delete("c"), "ok", agent=agent)
        self.assertIn("Delete c in", asked[0])
        for yes, count in (("once", 2), ("chat", 0)):
            for name in "abc":
                (out / name).write_text("x")
            asked.clear()
            if yes == "chat":
                self.play(delete("a"), "ok", agent=agent)
            self.m.config({"yes": yes})
            asked.clear()
            self.play(delete("b"), delete("c"), "ok", agent=agent)
            self.assertEqual(len({text.partition("?")[0] for text in asked}), count, asked)
        asked.clear()
        self.play(py("m.config({'yes': 'once'})"), "ok", agent=agent)
        self.assertIn("Change how long your yes counts?", asked[0])

    def test_a_question_shows_the_whole_command(self):
        out, agent, run = self.asking(lambda text: False)
        end = "touch " + "x" * 150 + "; rm -rf " + str(out)
        self.assertTrue(run(f"sh('sudo true; {end}')")[1][0].endswith(end))
        agent["allowed"].clear()
        said, texts = run(f"sh('sudo true; echo {'y' * 900}; {end}')")
        self.assertEqual(texts, [])
        self.assertIn("too long to show it whole", said)
        self.assertTrue((out / "a").exists())

    def test_where_it_asks(self):
        """The commands are only judged, never run."""
        out, agent, run = self.asking(lambda text: False)
        for name in (".env", ".env.example", "main.py", "a.txt", ".zshrc"):
            Path(name).write_text("x")
        kinds, guard = [], self.m.piece("guard").guard
        self.m.s["live"]["guard"]["need"] = lambda kind, text, folder=None: kinds.append(kind)
        ordinary = """
            git push origin main ;; git push -u origin feature/delete-user ;; git push --follow-tags ;; git push origin HEAD:dev
            git branch -D old ;; git add .env.example; git commit -m "push --force is bad" ;; git reset --soft HEAD~1 ;; git stash
            git log --grep=delete ;; gh pr create --fill ;; gh pr list --search deleted ;; kubectl get pods -n shop
            kubectl logs api-1 ;; terraform plan ;; terraform init ;; crontab -l ;; docker compose up -d ;; npm run build
            npm test -- --force ;; pytest -q -k delete ;; make clean ;; python3 main.py --apply ;; rm -rf build dist
            sed -i.bak s/a/b/ a.txt ;; echo .env >> .gitignore ;; cp .env.example .env.local ;; cat .env.example ;; cat ~/.zshrc
            grep -rn "terraform apply" docs ;; ls -la ~/Library/LaunchAgents ;; source venv/bin/activate ;; tar czf a.tgz main.py
            curl -sO https://a.example/x.env.html ;; find . -name '*.py' | xargs wc -l"""
        ordinary = [command.strip() for command in re.split(r";;|\n", ordinary) if command.strip()]
        self.assertGreaterEqual(len(ordinary), 30)
        for command in ordinary:
            guard(command)
            self.assertEqual(kinds, [], command)
        for kind, commands in {
                "change what": "git push --force ;; git push -qf origin x ;; git push --force-with-lease ;; git push origin --delete x ;; "
                               "git push origin :x ;; git push o +main ;; git -C a push -d o x ;; kubectl -n shop delete ns shop ;; "
                               "diskutil eraseDisk JHFS+ X disk9 ;; dd if=a of=/dev/disk9 ;; mkfs.ext4 /dev/sdz1 ;; rsync -a --delete a/ host:/b/ ;; "
                               "terraform destroy ;; terraform apply -auto-approve ;; gh repo delete a/b ;; aws s3 rm s3://a",
                "change your": "crontab new.txt ;; crontab -r ;; echo x | crontab ;; echo a >> ~/.zshrc ;; echo a >> \"$HOME/.zshrc\" ;; "
                               "cd && echo a >>.zshrc ;; tee -a ~/.bashrc ;; systemctl --user enable a ;; cp a.service ~/.config/systemd/user/ ;; cp a.plist ~/Library/LaunchAgents/",
                "install": "apk add git ;; pacman -S git ;; pacman -Syu ;; flatpak install a ;; zypper install a",
                "read browser": "secret-tool lookup a b ;; cat .env ;; source .env ;; . ./.env ;; grep KEY .env"}.items():
            for command in commands.split(" ;; "):
                kinds.clear()
                guard(command)
                self.assertTrue(any(found.startswith(kind) for found in kinds), command)
        kinds.clear()
        run("open('.env').read()"), run("open('.env.example').read()"), run("open('new', 'w')")
        self.assertEqual(kinds, ["read browser cookies, passwords or keys"])
        kinds.clear()
        run("m.edit('ask', 'TOOL = True', 'TOOL = True\\nX = 1')"), run("m.edit('status', 'def status', 'X = 1\\ndef status')")
        self.assertEqual(kinds, ["change ask"])
        kinds.clear()
        with unittest.mock.patch.dict(os.environ, HOME=os.getcwd()):
            run("os.remove('a.txt')"), run("open('b.txt', 'w')")
        self.assertEqual(kinds, [f"delete in {os.path.realpath(os.getcwd())}"])

    def test_a_change_of_the_selfcheck_is_asked_about(self):
        _, _, run = self.asking(lambda text: False)
        said, texts = run("m.edit('selfcheck', 'def selfcheck', 'X = 1\\ndef selfcheck')")
        self.assertEqual(texts, ["Change selfcheck, the part that tests every change before it goes live?"], said)
        self.assertFalse(self.m._changed("selfcheck"))
        self.assertEqual(run("m.edit('ask', 'TOOL = True', 'TOOL = True\\nX = 1')")[1], ["Change ask, a part that decides what you are asked about?"])

    def test_a_connection_lives_on(self):
        """Each run has a thread of its own. With luck the next one gets the number of the last, and nobody noticed."""
        import sqlite3
        self.addCleanup(setattr, sqlite3, "connect", sqlite3.connect)
        for code in ("import sqlite3\ndb = sqlite3.connect(':memory:')", "from sqlite3 import connect\ndb = connect(':memory:')"):
            agent, _ = self.play(py(code), "ok")
            self.assertEqual(agent["space"]["db"].execute("select 1").fetchone(), (1,))  # this is another thread for certain
            agent["space"]["db"].close()

    def test_as_on_linux(self):
        """What is different there, made up: no Linux is needed for it, and none is proven by it."""
        own, term, clip, ran = self.m.piece("programs"), self.m.piece("term"), self.m.piece("clipboard"), []
        with unittest.mock.patch("os.path.exists", lambda path: False):
            for bash, first in (("/run/bin/bash", ["/run/bin/bash", "-c", "set -o pipefail\nls"]), (None, ["/bin/sh", "-c", "ls"])):
                with unittest.mock.patch("shutil.which", lambda name: bash):
                    self.assertEqual(own.shell("ls"), first)
        with unittest.mock.patch("sys.platform", "linux"):
            for found in (PermissionError, 7):
                with unittest.mock.patch("os.pidfd_open", create=True, side_effect=found if found is PermissionError else None, return_value=found):
                    self.assertEqual(term.life(1), None if found is PermissionError else 7)

        def run(argv, **_):  # an X11 screen, where wl-copy is installed too
            ran.append(argv[0])
            if argv[0] == "pbcopy":
                raise FileNotFoundError
            return subprocess.CompletedProcess(argv, argv[0] == "wl-copy")
        self.m.s["ui"], self.m.s["live"]["term"]["term"] = {}, lambda do, arg=None: ran.append(arg[:7])
        with unittest.mock.patch.object(clip.subprocess, "run", run):
            self.m.clipboard("a")
        self.assertEqual(ran, ["pbcopy", "wl-copy", "xclip", "\x1b]52;c;"])
        with unittest.mock.patch("subprocess.run", side_effect=OSError):  # neither ps nor a clipboard, as over ssh
            self.m.clipboard("a")
            self.m.s["groups"] = {os.getpgid(0): "me"}
            self.assertEqual(own.table(), [(os.getpgid(0), "me")])
        self.m.s["groups"] = {}

        x11, wayland, ssh, cannot = {"DISPLAY": ":0"}, {"DISPLAY": ":0", "WAYLAND_DISPLAY": "w"}, {"SSH_TTY": "t", "DISPLAY": "x:10"}, "It cannot be opened from here. Its path "
        for env, works, size, want in (  # what the screen says after a copy
                (x11, "xclip", 1, "Copied."), (x11, "xclip", 70000, "Copied."), (wayland, "wl-copy", 1, "Copied."), (ssh, "xclip", 1, "Copied."),
                (x11, "", 1, "Sent to the terminal. Not on the clipboard? Install xclip."),
                (wayland, "", 1, "Sent to the terminal. Not on the clipboard? Install wl-clipboard."),
                (ssh, "", 1, "Sent to the terminal."), ({}, "", 1, "Sent to the terminal."),  # no screen: neither would help
                (x11, "", 70000, "Not copied: too long for the terminal. Install xclip."),
                (wayland, "", 70000, "Not copied: too long for the terminal. Install wl-clipboard."),
                (ssh, "", 70000, "Not copied: too long for the terminal.")):
            def only(argv, **_):
                if argv[0] != works:
                    raise FileNotFoundError
                return subprocess.CompletedProcess(argv, 0)
            with self.subTest(want, env=env), unittest.mock.patch.dict(os.environ, env), unittest.mock.patch.object(clip.subprocess, "run", only):
                for name in {"DISPLAY", "WAYLAND_DISPLAY", "SSH_CONNECTION", "SSH_TTY"} - set(env):
                    os.environ.pop(name, None)
                ran.clear()
                self.m.copy("a" * size)
                said, until = self.m.s["ui"]["say"]
                self.assertEqual((said, len(ran)), (want, size < 70000))
                self.assertEqual(until - time.monotonic() > 2, want != "Copied.")
                self.assertLessEqual(len(said), 72)  # what fits on the edge at 80 columns
                if env is ssh:
                    self.m.s["ui"]["say"] = None
                    self.m.piece("link").show("a.txt")
                    self.assertEqual(self.m.s["ui"]["say"][0], cannot + ("is copied." if works else "was sent to the terminal."))
                    ran.clear()
                    self.m.piece("link").show("a.txt")  # a double click copies once
                    self.assertEqual(ran, [])

    def test_the_store_is_safe(self):
        out, agent, run = self.asking(lambda text: False)
        for step in make("hello", "def hello():\n    return 1"):
            self.m.attempt(agent, *step)
        self.assertEqual(run("m.edit('hello', 'return 1', 'return 2')\nm.undo('hello')\nm.save_draft('x')\nm.save_draft('y')")[1], [])
        home = str(self.home.resolve())
        os.symlink(home, "link")
        for code in (f"os.remove('{home}/draft.txt')", f"open('{home}/pieces/hello.py', 'w')", f"shutil.rmtree('{home}')",
                     "os.remove('link/draft.txt')", f"write('{home}/draft.txt', '')", f"sh('rm -rf {home}')",
                     "sh('rm -rf ../*')"):
            with self.subTest(code=code):
                agent["allowed"].clear()
                self.assertTrue(any("keeps its own chats and tools" in text for text in run(code)[1]) or "*" in code)
        self.assertTrue((self.home / "pieces" / "hello.py").read_text())

    def test_a_normal_job_asks_nothing(self):
        out, agent, run = self.asking(lambda text: False)
        fresh = str(out / "fresh")
        for code in [
                "write('a.txt', 'x'); write('a.txt', 'y'); replace('a.txt', 'y', 'z'); os.remove('a.txt')",
                "d = tempfile.mkdtemp()\nPath(d, 'f').write_text('1')\nPath(d, 'f').write_text('2')\nshutil.rmtree(d)",
                "with tempfile.TemporaryDirectory() as d, tempfile.NamedTemporaryFile() as f:\n    open(d + '/x', 'w').write('1')",
                "sh('T=$(mktemp -d) && echo hi > $T/a && mv $T/a $T/b && cp $T/b out.txt && rm -rf $T')",
                "sh('F=$(mktemp); echo 1 > $F; gzip -c $F > one.gz; gunzip -f one.gz; rm $F')",
                "import zipfile\nwith zipfile.ZipFile('z.zip', 'w') as z:\n    z.writestr('q', '1')\nshutil.unpack_archive('z.zip', 'un')",
                "import json, sqlite3\njson.dump({}, open('j', 'w'))\nc = sqlite3.connect('db'); c.execute('create table t(a)'); c.close()",
                "Path('mod.py').write_text('X = 1')\nimport sys, subprocess\nsubprocess.run([sys.executable, '-c', 'import mod'])",
                "sh('git init -q . && git add -A . ; git status --short | head -3; ls -la > list.txt 2>&1; rm -rf .git')",
                f"os.makedirs('{fresh}/in')\nopen('{fresh}/in/n', 'w').write('1')\nopen('{fresh}/in/n', 'a').write('2')\nshutil.rmtree('{fresh}')",
                f"sh('rm -f {out}/w.txt; touch {out}/w.txt'); sh('echo 1 > {out}/w.txt'); os.remove('{out}/w.txt')",
                f"open('{out}/new.bin', 'wb').write(bytes([255, 0]))\nopen('{out}/new.txt', 'w').write('hi')"]:
            with self.subTest(code=code):
                said, texts = run(code)
                self.assertEqual((texts, "did not allow" in said, "Traceback" in said), ([], False, False), said)
        self.assertEqual({f["path"] for f in self.m.piece("watch").files(agent)}, {f"{out}/new.bin", f"{out}/new.txt"})
        self.assertTrue(os.environ["TMPDIR"].startswith(self.m.s["temp"]))

    def with_screen(self):
        self.home.mkdir(exist_ok=True)
        self.m.s.update(screen=True, log=self.home / "log")
        self.m.s["log"].write_text("")

    def test_a_question_with_choices(self):
        self.with_screen()

        def user():
            while not (self.m.s["agent"] or {}).get("question"):
                time.sleep(0.02)
            self.asked = self.m.s["agent"]["question"]["text"]
            self.m.answer("blue")
        threading.Thread(target=user, daemon=True).start()
        agent, tries = self.play(py("ask('Which?', ['red', 'blue'])"), "ok")
        self.assertEqual((self.asked, tries[0]["output"], agent["question"]), ("Which?", "blue", None))

    def test_stop_ends_everything_soon(self):
        self.assertLess(self.stopped_after(py("sh('sleep 30')"), lambda a: a["procs"]), 2.5)
        self.assertLess(self.stopped_after(py("import subprocess\nsubprocess.run('sleep 31', shell=True)"),
                                           lambda a: self.m.programs()), 2.5)
        stuck = py("import threading\nl = threading.Lock()\nl.acquire()\nl.acquire()")
        self.assertLess(self.stopped_after(stuck, lambda a: a["items"] and a["items"][-1].get("running")), 2.5)
        self.with_screen()
        self.assertLess(self.stopped_after(py("ask('Go?')"), lambda a: a["question"]), 2.5)
        agent, _ = self.play("works again")
        self.assertEqual(agent["items"][-2]["text"], "works again")

    def test_temporary_files_do_not_hang(self):
        code = ("import tempfile\ntempfile.tempdir = None\ndef t():\n    d = tempfile.mkdtemp()\n"
                "    with tempfile.NamedTemporaryFile() as f:\n        return bool(d and f)\nt()")
        begun = time.monotonic()
        _, tries = self.play(py(code), "ok")
        self.assertEqual((tries[0]["result"], tries[0]["ok"]), ("True", True))
        self.assertLess(time.monotonic() - begun, 5)

    def test_time_limit_and_inner_calls(self):
        code = "def slow(n):\n    sh('echo a')\n    return sh(f'sleep {n}', timeout=0.3)"
        _, tries = self.play(make("slow", code), ("slow", {"n": 5}), "ok")
        self.assertEqual([c["call"] for c in tries[1]["calls"]], ['sh("echo a")', 'sh("sleep 5", timeout=0.3)'])
        self.assertIn("stopped after 0.3 seconds", tries[1]["result"])

    def test_programs_left_running(self):
        agent, _ = self.play(py("import subprocess\np = subprocess.Popen(['sleep', '30'])"), "ok")
        self.assertEqual(agent["items"][-1]["running"], ["sleep 30"])
        self.m.stop_programs()
        agent["space"]["p"].wait(5)
        self.assertEqual(self.m.programs(), [])

    def test_file_changes_are_shown(self):
        Path("f.txt").write_text("one\ntwo\n")
        edit = "def str_edit(path, old, new):\n    text = open(path).read()\n    open(path, 'w').write(text.replace(old, new))"
        agent, tries = self.play(py("open('f.txt', 'a').write('three\\n')"), make("str_edit", edit),
                                 ("str_edit", {"path": "f.txt", "old": "two", "new": "2"}), "ok")
        self.assertEqual([t["calls"][-1]["call"] for t in (tries[0], tries[2])], ['changed("f.txt")'] * 2)
        done = agent["items"][-1]["files"]
        self.assertEqual([(f["path"], f["add"], f["del"]) for f in done], [("f.txt", 2, 1)])

    def test_a_message_is_read_at_the_next_step(self):
        agent, tries = self.play(py("m.send('STOP, keep the docs')\nm.send('and say why')"), py("2"), "ok", text="clean up")
        asked = [[x["content"] for x in request["messages"] if x["role"] == "user"] for request in self.server.requests]
        self.assertEqual(asked, [["clean up"], *[["clean up", "STOP, keep the docs", "and say why"]] * 2])
        self.assertTrue(tries[0]["ok"])  # the step that ran was not broken off
        self.assertEqual([x["role"] for x in self.server.requests[1]["messages"]], ["system", "user", "assistant", "tool", "user", "user"])
        late = self.m._function("model")

        def model(*args, **kwargs):  # it comes while the last answer is written
            message = late(*args, **kwargs)
            if message["content"] == "one":
                agent["queue"].append("late")
            return message
        self.m.s["live"]["model"]["model"] = model
        self.play("one", "two", text="again", agent=agent)
        self.assertEqual([i.get("text", i["kind"]) for i in agent["items"][-6:] if i["kind"] != "thought"], ["one", "done", "late", "two", "done"])

    def test_deleted_and_replaced_files_are_named(self):
        for name in ("a.txt", "b.txt", "c.txt", "d.txt", "e.txt", "same.txt"):
            Path(name).write_text("one\n")
        for name in ("photo.jpg", "old.jpg", "still.jpg"):
            Path(name).write_bytes(b"\xff\xd8" + name.encode())
        Path("build/deep").mkdir(parents=True), Path("build/deep/x").write_text("x"), Path("tree").mkdir(), Path("tree/y").write_text("y")
        steps = [py("import os, shutil\nos.remove('a.txt')\nshutil.rmtree('tree')"), py("sh('rm b.txt; rm -rf build; cat same.txt still.jpg')"),
                 py("sh('mv c.txt new.txt; echo two > d.txt; cp old.jpg photo.jpg')"), make("last", "def last():\n    sh('echo x > born && rm born')\n    open('old.jpg', 'wb').write(bytes([255, 1]))\n    open('e.txt', 'a').write('two\\n')\n    open('t.new', 'w').write('q')\n    os.replace('t.new', 'same.txt')"), ("last", {})]
        agent, tries = self.play(*steps, "ok")
        self.assertEqual({(f["path"], f.get("word"), f["add"], f["del"]) for f in agent["items"][-1]["files"]}, {
            ("a.txt", "deleted", 0, 1), ("tree", "deleted", 0, 0), ("b.txt", "deleted", 0, 1), ("build", "deleted", 0, 0), 
            ("d.txt", None, 1, 1), ("photo.jpg", "replaced", 0, 0), ("old.jpg", "replaced", 0, 0), ("e.txt", None, 1, 0), ("same.txt", None, 1, 1), ("new.txt", "renamed", 0, 0)})
        self.assertEqual([c["diff"]["path"] for c in tries[4]["calls"] if c["diff"]], ["e.txt", "same.txt"])

    def test_queue_and_empty_answers(self):
        agent, _ = self.play(py("m.send('second')"), "one", "two", text="first")
        self.assertEqual([i.get("text", i["kind"]) for i in agent["items"] if i["kind"] in ("user", "text", "done")],
                         ["first", "second", "one", "done"])
        agent, _ = self.play(py("1"), "", "fine")
        self.assertEqual(agent["items"][-2]["text"], "fine")
        agent, _ = self.play(py("1"), "", "")
        self.assertIn("empty answer twice", agent["items"][-2]["text"])

    def test_compaction_keeps_the_words(self):
        agent, _ = self.play(py("print('x' * 11000)"), "first done", text="the first words, exactly")
        long = {"error": {"message": "maximum context length is 4000 tokens"}}
        self.play(long, long, "SUMMARY", "second done", text="the second words, exactly", agent=agent)
        self.assertEqual(agent["items"][-2]["text"], "second done")
        sent = json.dumps(self.server.requests[-1]["messages"])
        for words in ("the first words, exactly", "the second words, exactly", "SUMMARY"):
            self.assertIn(words, sent)
        self.assertNotIn("x" * 5000, sent)

    def test_spawn(self):
        _, tries = self.play(py("spawn(['a', 'b'])"), "child", "child", "ok")
        self.assertIn("['child', 'child']", tries[0]["output"])
        agents = tries[0]["calls"][0]["agents"]
        self.assertEqual([a["task"] for a in agents], ["a", "b"])
        self.assertEqual([[i["text"] for i in a["items"] if i["kind"] == "text"] for a in agents], [["child"]] * 2)
        saved = self.m.new_agent(resume=True)["items"]
        self.assertEqual([i for i in saved if i["kind"] == "try"][0]["calls"][0]["agents"][0]["task"], "a")

    def test_nothing_reaches_the_terminal(self):
        code = "import subprocess, sys\nsubprocess.Popen([sys.executable, '-c', 'import sys; print(\"LEAK\", file=sys.stderr)']).wait()"
        tui = (f"import os\ndef tui():\n    out = m.attempt(m.s['agent'], 'python', {{'code': {code!r}, 'note': 'x'}})\n"
               "    os.write(m.s['tty_out'], b'SCREEN ' + str('LEAK' in out).encode())\n")
        (self.home / "pieces").mkdir(parents=True)
        (self.home / "pieces" / "tui.py").write_text(tui)
        import pty
        master, slave = pty.openpty()
        env = {**os.environ, "MONOLITH_HOME": str(self.home), "PYTHONPATH": str(ROOT)}
        process = subprocess.Popen([sys.executable, "-m", "monolith"], stdin=slave, stdout=slave, stderr=slave, env=env)
        seen, end = b"", time.monotonic() + 15
        while time.monotonic() < end and process.poll() is None or select.select([master], [], [], 0.3)[0]:
            if select.select([master], [], [], 0.1)[0]:
                seen += os.read(master, 4096)
        os.close(slave), os.close(master)
        self.assertIn(b"SCREEN True", seen)
        self.assertNotIn(b"LEAK", seen)


if __name__ == "__main__":
    unittest.main()
