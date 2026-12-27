"""The user's own Python: the first level, beside and above the agent."""
import os, sys, time, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_core
from test_core import boot, py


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
        self.ready(py("import time; time.sleep(1.2); print('done')"), "ok", py("import time; time.sleep(9)"))
        self.type("work\r", False)
        self.until(lambda: any(x.get("running") for x in self.agent["items"]))
        self.type("/2 ** 10\r", False)
        self.until(lambda: any(x["kind"] == "try" and x["output"] == "1024" for x in self.agent["items"]))
        self.type("/while True: pass\r", False)
        time.sleep(0.3)
        self.assertTrue(self.agent["busy"])
        mine = self.type("\x1b")
        self.assertEqual((mine["result"], self.agent["items"][-1]["stopped"]), ("stopped", False))
        self.assertEqual([x["output"] for x in self.agent["items"] if x["kind"] == "try" and not x.get("own")], ["done"])
        self.type("/agent('sleep')\r", False)  # whoever is stopped stops the one it waits for
        self.until(lambda: self.agent["items"][-1].get("running") and not self.agent["items"][-1].get("own") and not self.agent["items"][-1].get("writing"))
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
        self.assertEqual(m.sessions()[0]["title"], "/x = 1")
        self.type("/import time; time.sleep(1.5); 'late'\r", False)  # still runs when what follows it is written
        self.until(lambda: self.agent["items"][-1].get("running"))
        self.type("go\r", False)
        self.until(lambda: self.agent["items"][-1]["kind"] == "done")
        again = m.new_agent(self.agent["id"], show=False)
        self.assertEqual([x["kind"] for x in again["items"] if x["kind"] != "thought"], ["try", "user", "try", "text", "done"])
        self.until(lambda: not m.s["user"]["busy"])
        time.sleep(0.1)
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
        self.shown()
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
        self.until(lambda: self.agent["items"][-1].get("running"))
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
