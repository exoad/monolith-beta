"""The user's own Python: the first level, beside and above the agent."""
import os, sys, time, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_core
from test_core import boot, py


GO = "while not os.path.exists('go'): time.sleep(0.01)"  # code that waits for the test, not for a time


class User(unittest.TestCase):
    play = test_core.Core.play

    def setUp(self):
        test_core.Core.setUp(self)
        self.m.s.update(screen=True, ui={})

    def ready(self, *steps):
        self.play("ready")
        self.server.steps = list(steps)
        self.agent = self.m.new_agent()
        self.m.frame("draw", 80, 24)
        return self.m

    def type(self, text, wait=True):
        for event in self.m.keys(text.encode(), True)[0]:
            self.m.frame("event", event)
        self.m.frame("draw", 80, 24)
        while wait and (self.m.s.get("user", self.agent)["busy"] or self.agent["busy"]):
            time.sleep(0.01)
        return next((x for x in reversed(self.agent["items"]) if x.get("own")), None)

    def until(self, true):
        end = time.monotonic() + 8
        while not true():
            self.assertLess(time.monotonic(), end)
            time.sleep(0.01)

    def shown(self):
        return "\n".join("".join(c[0] for c in line).rstrip() for line in self.m.frame("draw", 80, 40)[0])

    def test_values_stay(self):
        self.ready()
        self.assertEqual(self.type("/x = 5\r")["output"], "")
        self.assertEqual(self.type("/x * 2\r")["output"], "10")
        self.assertEqual(self.type("/_ + 1\r")["output"], "11")
        self.assertEqual(self.type("/x\r")["output"], "5")
        bad = self.type("/x + nope\r")
        self.assertEqual((bad["ok"], bad["result"]), (False, "NameError: name 'nope' is not defined"))
        self.assertIn("Traceback", bad["output"])
        self.assertRegex(self.shown(), r"  /x = 5\n\n  /x \* 2\n  └ 10\n[^x]*/_ \+ 1\n  └ 11\n")

    def test_the_last_line_of_a_tool_stands_there_once(self):
        self.ready(("facts", {}), "ok").define("facts", "def facts():\n    return 'one\\ntwo\\nthree'\n")
        self.type("go\r")
        self.assertIn("  facts()\n  │ one\n  │ two\n  └ three\n", self.shown())

    def test_a_message_is_a_call(self):
        self.ready("It is fine.", "One.", "Two.", "Three.", py("print(user.files, user.reply)"), "Seen.")
        self.type("how is it?\r")
        self.assertEqual(self.type("/_\r")["output"], "It is fine.")
        self.type("/reply = agent('count')\r")
        self.type("/files = ['a', 'b']\r")
        self.type("/for f in files: agent(f'check {f}')\r")
        self.assertEqual([x["text"] for x in self.agent["items"] if x["kind"] == "user"], ["how is it?", "count", "check a", "check b"])
        self.assertEqual(self.type("/reply\r")["output"], "One.")
        self.type("look\r")
        self.assertEqual(next(x["output"] for x in reversed(self.agent["items"]) if x["kind"] == "try"), "['a', 'b'] One.")

    def test_the_same_function_one_level_down(self):
        self.ready("Here.", "There.", py("agent('dig')"), "Dug.", "Deep.")
        self.assertIn(self.type("/both = agent(['a', 'b']); sorted(both)\r")["output"], "['Here.', 'There.']")
        self.type("go\r")
        self.assertEqual([x["output"] for x in self.agent["items"] if x["kind"] == "try"][-1], "Dug.")
        self.assertEqual([x["text"] for x in self.agent["items"] if x["kind"] == "user"], ["go"])

    def test_beside_the_work_and_esc(self):
        self.ready(py(f"import os, time\n{GO}\nprint('done')"), "ok", py("import time; time.sleep(9)"))
        self.type("work\r", False)
        self.until(lambda: any(x.get("running") for x in self.agent["items"]))
        self.type("/2 ** 10\r", False)
        self.until(lambda: any(x["kind"] == "try" and x["output"] == "1024" for x in self.agent["items"]))
        self.type("/while True: pass\r", False)
        self.until(lambda: self.agent["items"][-1]["code"] == "while True: pass")
        self.type("\x1b", False)
        self.until(lambda: not self.m.s["user"]["busy"])
        self.assertTrue(self.agent["busy"])
        open("go", "w").close()
        self.until(lambda: not self.agent["busy"])
        mine = next(x for x in reversed(self.agent["items"]) if x.get("own"))
        self.assertEqual((mine["result"], self.agent["items"][-1]["stopped"]), ("stopped", False))
        self.assertEqual([x["output"] for x in self.agent["items"] if x["kind"] == "try" and not x.get("own")], ["done"])
        self.type("/agent('sleep')\r", False)  # whoever is stopped stops the one it waits for
        self.until(lambda: (self.agent["items"] or [{}])[-1].get("running") and not self.agent["items"][-1].get("own") and not self.agent["items"][-1].get("writing"))
        self.type("\x1b")
        self.assertTrue(self.agent["items"][-1]["stopped"])

    def test_who_is_asked(self):
        os.mkdir("bin")
        with open("bin/brew", "w") as file:
            file.write("#!/bin/sh\necho ran >> " + os.path.abspath("ran.txt") + "\n")
        os.chmod("bin/brew", 0o755)
        os.environ["PATH"] = os.path.abspath("bin") + ":" + os.environ["PATH"]
        m, ran = self.ready(), lambda: len(open("ran.txt").readlines()) if os.path.exists("ran.txt") else 0
        m.define("setup", "def setup():\n    'Set up.'\n    return sh('brew install x')\n")
        m.piece("ask").wait = None
        m.s["live"]["ask"]["wait"] = lambda question, known=None: self.asked.append(question["text"])
        self.asked = []
        self.type("/sh('brew install x')\r")
        self.type("/def f(): return sh('brew install x')\r\r")
        self.type("/f()\r")
        self.assertEqual((ran(), self.asked), (2, []))
        self.type("/setup()\r")  # a tool of the agent, whoever calls it
        self.assertEqual((ran(), len(self.asked)), (2, 1))
        code = ("import threading\ntry:\n    m.user(\"sh('brew install x')\")\nexcept Exception as e:\n    print(e)\n"
                "t = threading.Thread(target=m.user, args=(\"sh('brew install x')\",)); t.start(); t.join()\n"
                "import _thread, time; _thread.start_new_thread(m.user, (\"sh('brew install x')\",)); time.sleep(0.3)\n")
        self.server.steps = [py(code), py("user.f()"), "ok"]
        self.type("go\r")
        self.assertEqual((ran(), len(self.asked)), (2, 2))
        self.assertIn("Only the user can type here.", str(self.agent["items"]))

    def test_older_files_are_kept(self):
        with open("notes.txt", "w") as file:
            file.write("mine")
        os.utime("notes.txt", (1, 1))
        self.ready()
        time.sleep(0.05)
        said = self.type("/import os; os.remove('notes.txt')\r")["output"]
        self.assertIn("1 older file deleted: notes.txt; copies are in ", said)

    def test_what_is_picked(self):
        m = self.ready()
        self.type("/model\r")
        self.assertIn("In use.", self.shown())
        m.define("greet", "def greet(name='you'):\n    'Say hello.'\n    return 'hello ' + name\n")
        self.type("\x03/")
        self.assertEqual(m.menu("entries")[0][:3], ("/greet", "Made by the agent. Say hello.", "/greet"))
        self.assertNotIn("transcript", str(m.menu("entries")))
        self.type("tran")
        self.assertEqual(m.menu("entries")[0][0], "/transcript")
        self.assertEqual(self.type("\x03/greet\r")["output"], "hello you")
        m.define("greet", m.show("greet").replace("hello", "hi"))
        self.type("/undo gre\r")
        self.assertEqual(self.type("/greet('me')\r")["output"], "hello me")

    def test_it_is_saved_with_the_chat(self):
        m = self.ready(py("import time; time.sleep(0.5)"), "ok")
        self.type("/x = 1\r")
        self.assertEqual(next(row["title"] for row in m.sessions() if row["id"] == self.agent["id"]), "/x = 1")
        self.type(f"/import os, time\n{GO}\n'late'\r".replace("\n", "\x1b[13;2u"), False)  # still runs when what follows it is written
        self.until(lambda: (self.agent["items"] or [{}])[-1].get("running"))
        self.type("go\r", False)
        self.until(lambda: (self.agent["items"] or [{}])[-1]["kind"] == "done")
        again = m.new_agent(self.agent["id"], show=False)
        self.assertEqual([x["kind"] for x in again["items"] if x["kind"] != "thought"], ["try", "user", "try", "text", "done"])
        open("go", "w").close()
        self.until(lambda: m.new_agent(self.agent["id"], show=False)["items"][-1].get("output"))
        again = m.new_agent(self.agent["id"], show=False)
        self.assertEqual((again["items"][-1]["output"], again["messages"]), ("late", self.agent["messages"]))

    def test_all_that_came_out_is_shown(self):
        m = self.ready("fine")
        m.define("moon", "def moon(n=16):\n    'Draw.'\n    return '\\n'.join(f'line {i}.' for i in range(n))\n")
        self.type("/moon()\r")
        for later in ("", "hello\r"):  # and it stays, whatever comes after it
            self.type(later)
            self.assertEqual([f"line {i}." in self.shown() for i in range(16)], [True] * 16)
        self.type("/moon(90)\r")
        rows = lambda: ["".join(s[0] for s in r["spans"]) for r in m.transcript(80)]
        m.frame("draw", 80, 24), self.shown()  # a window that became taller
        self.assertIn("  └ 57 more", rows())
        self.assertIn("  │ line 32.", rows())
        self.assertNotIn("  │ line 33.", rows())
        m.s["ui"]["open"].add(next(r["act"] for r in m.transcript(80) if "57 more" in str(r["spans"]))[1])
        self.assertIn("  └ line 89.", rows())

    def test_ctrl_o_stays_where_one_looks(self):
        m = self.ready(*[py("print('a\\nb\\nc\\nd')"), "said"] * 12)
        for i in range(12):
            self.type(f"message {i}\r")

        def settled():
            for _ in range(30):
                m.scroll("step"), m.frame("draw", 80, 24)
            return "\n".join("".join(c[0] for c in line).rstrip() for line in m.frame("draw", 80, 24)[0])
        settled()
        for _ in range(2):  # opened, then closed
            self.type("\x0f")
            self.assertRegex(settled(), r"said\n[\s]*╭")
            self.assertTrue(m.s["ui"]["follow"])
        m.scroll("by", -20)
        settled()
        ui = m.s["ui"]
        act = next(r["act"] for r in ui["rows_now"][ui["top"]:] if r.get("act"))
        at = lambda: next(i for i, r in enumerate(ui["rows_now"]) if r.get("act") == act) - ui["top"]
        before = at()
        self.type("\x0f")
        settled()
        self.assertEqual(at(), before)

    def test_an_agent_that_tries_things_takes_no_chat_away(self):
        m = self.ready(py("a = m.new_agent(); m.turn(a, 'hello'); g = m.frame('draw', 40, 10)\nprint(a['child'], a is m.s['agent'])"), "inner", "ok",
                       py("b = m.new_agent(show=True); print(b is m.s['agent'])"))
        self.type("go\r")
        self.assertEqual([x["output"] for x in self.agent["items"] if x["kind"] == "try"][0], "True False")
        self.assertEqual(([x["text"] for x in self.agent["items"] if x["kind"] == "user"], m.s["agent"] is self.agent, len(m.sessions())), (["go"], True, 2))
        self.type("/import time; new()\r")  # the user's own code does show it
        self.assertIsNot(m.s["agent"], self.agent)

    def message(self, text, kept=True):
        """What the model gets for this; with something in the box still there it was not sent."""
        self.type(text + "\r")
        self.assertEqual(self.m.s["ui"]["edit"]["text"] == "", kept, self.m.s["ui"]["say"])
        return self.server.requests[-1]["messages"][-1]["content"]

    def test_a_message_is_an_f_string(self):
        m = self.ready(*["fine"] * 60)
        m.define("get_mp3", "def get_mp3(url: str, folder='music'):\n    'Get a song.'\n    return url\n")
        for code in ("files = ['a.csv', 'b.csv']", "n = 1", "many = list(range(412))", "name = 'Ada'", "d = {'a b': 'deep', 'long': 'x' * 3000}", "ran = []"):
            self.type(f"/{code}\r")
        for typed, sent in (("which of {files} are big?", "which of ['a.csv', 'b.csv'] are big?"), ("{files[0]} and {files[n]} {files[-1]}", "a.csv and b.csv b.csv"),
                            ("hi {name}, not {{name}}", "hi Ada, not {name}"), ("take {get_mp3}", "take get_mp3(url, folder='music')"), ("{d['a b']} {n.real}", "deep 1")):
            self.assertEqual(self.message(typed), sent)
            self.assertEqual([(x["text"], x["sent"]) for x in self.agent["items"] if x["kind"] == "user"][-1], (typed, sent))
        self.assertEqual(self.message("into dutch: {_}"), "into dutch: fine")
        self.assertRegex(self.message("look at {many}"), r"^look at `user\.many` \(in python; list of 412, begins: \[0, 1, 2.* …\)$")
        self.assertRegex(self.message("read {d['long']}"), r"^read `user\.d\['long'\]` \(in python; str of 3000, begins: xxx.* …\)$")
        again = m.new_agent(self.agent["id"], show=False)
        self.assertEqual((again["asks"], again["messages"]), (self.agent["asks"], self.agent["messages"]))
        for text in ("{}", "{ files }", "{name is open", "a } {", "{gone} {{gone}}", '{"name": "x", "n": 1}', "{n, 2} {3} {id} {print}", "p { color: red }", "import {files, name} from 'x'",
                     "{name:>5}", "a{2,3}", "{status} {user} {theme} {m}", "{ran.append(1)} {n + 1} {len(files)} {files[gone]}", "{[f for f in files]}"):
            self.assertEqual(self.message(text), text)
        self.assertEqual(m.s["user"]["space"]["ran"], [])
        self.type("/agent('{name}')\r")
        self.assertEqual(self.server.requests[-1]["messages"][-1]["content"], "{name}")
        self.message("first {files[7]}", False)  # it stays in the box
        self.assertEqual((m.s["ui"]["say"][0], m.s["ui"]["edit"]["text"]), ("IndexError: list index out of range", "first {files[7]}"))

    def test_the_agent_hears_what_the_user_ran(self):
        m = self.ready(*["fine"] * 30)
        told = lambda: [x["content"] for x in self.server.requests[-1]["messages"][1:] if x["role"] == "user"]
        self.message("hello")
        self.assertEqual(told(), ["hello"])
        for code in ("/x = 5", "/x * 2", "/x + gone", "/help()", "/copy('a')", "/yes('chat')", "/stop()"):
            self.type(code + "\r")
        self.assertEqual(len([r for r in self.server.requests if r["messages"][-1]["content"] == "hello"]), 1)  # nothing was asked by it
        self.message("and now")
        before, heard, text = told()
        self.assertRegex(heard, r"^\[from the harness\] The user ran this [^\n]*\n\n/x = 5\n\n/x \* 2\n10\n\n/x \+ gone\nNameError: name 'gone' is not defined$")
        self.assertEqual((before, text), ("hello", "and now"))
        self.message("again")
        self.assertEqual(told()[2:], ["and now", "again"])  # told once
        self.type("/undo('prompt')\r"), self.type("/agent('count')\r"), self.type("/y = agent('more')\r")
        self.message("next")
        self.assertEqual([x.partition("\n\n")[2] or x for x in told()[4:]], ["/undo('prompt')\nprompt has no earlier version.", "count", "more", "/y = agent('more')", "next"])
        self.type("/'old ' * 900\r"), self.type("/'mid ' * 200\r"), self.type("/'\\n'.join(map(str, range(700)))\r")
        self.message("long")
        heard = told()[-2]
        self.assertLess(len(heard), 4500)
        self.assertIn("\n0\n1\n2\n", heard)
        self.assertIn("\n698\n699", heard)
        self.assertIn("mid mid", heard)
        self.assertRegex(heard, r"old old[^|]*characters left out[^|]*mid mid")
        self.type("/z = 1\r")
        again = m.new_agent(self.agent["id"])  # closed and opened: what was not told yet still is, the rest is not told twice
        self.agent = again
        self.message("back")
        self.assertRegex(told()[-3], r"\n\n/z = 1$")
        self.assertEqual(sum("/x = 5" in x for x in told()), 1)

    def test_pasted_braces(self):
        self.ready(*["fine"] * 9)
        self.type("/name = 'Ada'\r")
        paste = lambda text: self.message(f"\x1b[200~{text}\x1b[201~")
        for text in ("{\n" + '  "name": "{name}",\n' * 12 + "}", "a {\n  color: red;\n}\nb { name }", "def f(name, x):\n    return f'{x} {name.upper()}'"):
            self.assertEqual(paste(text), text)  # a long one is folded and never read
        self.assertEqual(paste("print(f'{name}')"), "print(f'Ada')")  # a name that is there by chance: it has the color

    def test_braces_are_seen_and_offered(self):
        m = self.ready("fine")
        self.type("/files = ['a']\r"), self.type("/fetch = 5\r")
        self.type("use {")
        self.assertIn("{files}   list  ['a']", self.shown())
        self.type("fi\r")
        self.assertEqual(m.s["ui"]["edit"]["text"], "use {files}")
        self.type(" {gone}")
        foot = [c for c in m.frame("draw", 80, 24)[0][-2] if c[0].strip(" │")]
        self.assertEqual({c[1] for c in foot[3:10]}, {"tool"})
        self.assertEqual({c[1] for c in foot[:3] + foot[10:]}, {"text"})
        self.type("\r")
        row = next(r for r in m.transcript(80) if r["act"] and r["bg"] == "band")
        m.act(row["act"])
        self.assertIn("use {files} {gone}\n    use ['a'] {gone}", self.shown())
        self.type("{"), self.type("\r")
        self.assertEqual(self.server.requests[-1]["messages"][-1]["content"], "{")  # enter alone sends

    def test_words_after_a_name_do_not_run_it(self):
        self.ready("ok")
        self.type("hello\r")
        for text in ("/new ideas for the parser", "/quit smoking: write me a plan"):
            self.type(text + "\r")
            self.assertEqual((self.m.s["agent"], self.m.s["ui"]["edit"]["text"], self.m.s["quit"]), (self.agent, text, False))
            self.type("\x15")

    def test_what_still_runs_at_the_end_is_saved(self):
        m = self.ready()
        self.type("/print('some'); import time\nwhile True: time.sleep(0.01)\r".replace("\n", "\x1b[13;2u"), False)
        self.until(lambda: self.agent["items"] and "some" in self.agent["items"][-1]["output"])
        m.piece("main").shut()
        again = m.new_agent(self.agent["id"], show=False)["items"][-1]
        self.assertEqual((again["result"], again["output"][:4]), ("stopped", "some"))

    def test_nothing_gives_no_row(self):
        self.ready("One.", "Two.")
        self.type("/for x in 'ab': agent(x)\r")
        self.assertIn("agent(x)\n\n  a\n\n  One.", self.shown())
        self.assertNotIn("None", self.shown())

    def test_another_chat_ends_what_runs(self):
        m = self.ready(*["ok"] * 50)
        self.type("/while True: agent('more')\r", False)
        self.until(lambda: len(self.agent["items"]) > 5)
        self.type("/new\r", False)
        self.until(lambda: not m.s["user"]["busy"])
        self.assertIsNot(m.s["agent"], self.agent)
        self.assertEqual(m.s["agent"]["items"], [])

    def test_programs_belong_to_who_started_them(self):
        m = self.ready(py("import time; time.sleep(9)"))
        self.type("go\r", False)
        self.until(lambda: (self.agent["items"] or [{}])[-1].get("running"))
        self.type("/sh('sleep 1; echo whole')\r", False)
        time.sleep(0.3)
        self.assertEqual(m.programs(), [])
        m.stop()
        self.until(lambda: not self.agent["busy"])
        self.until(lambda: not m.s["user"]["busy"])
        self.assertIn("whole", str([x["output"] for x in self.agent["items"] if x.get("own")]))

    def test_a_menu_from_before_is_taken_back(self):
        old = 'COMMANDS = {}\n\n\ndef menu(do, *args):\n    return {"follow": len, "rows": list}[do](*args)\n'
        for folder, name in (("pieces", "menu"), ("history/menu", "0001"), ("history/menu", "0002")):
            (self.home / folder).mkdir(parents=True, exist_ok=True)
            (self.home / folder / (name + ".py")).write_text(old + f"# {name}\n")
        self.m = m = boot(self.home)
        m.s.update(screen=True, ui={})
        m.menu("hint")
        self.ready()
        self.assertEqual(self.type("/1 + 1\r")["output"], "2")
        self.assertEqual(m.show("menu"), m.s["base"]["menu"])
        self.assertEqual(len(list((self.home / "history" / "menu").glob("undone-*.py"))), 3)


if __name__ == "__main__":
    unittest.main()
