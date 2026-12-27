"""A model that goes in circles is told once and ended much later; real work that repeats is left alone."""
import json, os, sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_core
from test_core import make, py

TOLD, WAIT = "This is the same as before", py("sh('echo waiting')")


class Circles(unittest.TestCase):
    setUp, play = test_core.Core.setUp, test_core.Core.play

    def said(self, *steps, **more):
        """Play steps; returns the agent, and after which calls the message came."""
        agent, self.tries = self.play(*steps, **more)
        results = [x["content"] for x in agent["messages"] if x["role"] == "tool"]
        return agent, [i + 1 for i, text in enumerate(results) if TOLD in text]

    def quiet(self, *steps, **more):
        agent, told = self.said(*steps, "ok", **more)
        self.assertEqual((told, agent["items"][-2]["text"], self.server.steps), ([], "ok", []))
        return agent

    def test_told_once_and_the_model_stops(self):
        agent, told = self.said(*[WAIT] * 9, "the answer")
        self.assertEqual((told, agent["items"][-2]["text"], agent["failed"]), ([4], "the answer", False))
        self.assertTrue(all(t["ok"] for t in self.tries))  # the same run again is no reason for a tool

    def test_ended_although_the_model_goes_on(self):
        agent, told = self.said(*[WAIT] * 21, "never")
        self.assertEqual((told, len(self.tries), self.server.steps, agent["failed"]), ([4], 21, ["never"], True))
        self.assertIn('last 20 calls brought nothing new. The last one was sh(\'echo waiting\'): waiting', agent["items"][-2]["text"])
        self.play("fine", agent=agent, text="next")
        self.assertEqual(agent["items"][-2]["text"], "fine")
        self.assertIn("The turn was ended", str(self.server.requests[-1]["messages"][-1]))

    def test_a_server_error_after_the_message(self):
        agent, told = self.said(*[WAIT] * 4, {"error": {"message": "busy"}}, "ok")
        self.assertEqual((told, agent["items"][-2]["text"]), ([4], "ok"))

    def test_another_wait_is_told_too_and_work_goes_on(self):
        num = make("num", "def num(n):\n    return n")
        agent, told = self.said(*[WAIT] * 4, num, *[("num", {"n": n}) for n in range(9)], *[py("sh('echo b')")] * 6, py("print('last')"), "ok")
        self.assertEqual((told, self.tries[-1]["output"]), ([4, 19], "last"))

    def test_pairs_waiting_and_broken_calls(self):
        self.assertEqual(self.said(*[py("sh('echo a')"), py("sh('echo b')")] * 3, "ok")[1], [5])
        wait = [py(f"import time\ntime.sleep(0.0{i})  # look {i}\nsh('sleep 0.0{i}; echo queued')") for i in range(1, 5)]
        self.assertEqual(self.said(*wait, "ok")[1], [4])
        self.assertEqual(self.said(*[py("1 / 0")] * 4, "ok")[1], [4])
        self.assertEqual(self.said(*[("nothing", {"a": 1, "note": str(i)}) for i in range(4)], "ok")[1], [4])
        self.assertEqual(self.said(*[("python", ["no object"])] * 4, "ok")[1], [4])

    def test_results_that_differ(self):
        self.quiet(make("job", "def job():\n    import time\n    return f'10 rows in {time.perf_counter_ns()}s'"), *[("job", {})] * 8)

    def test_paging_and_loops_are_left_alone(self):
        for i in range(8):
            Path(f"f{i}.txt").write_text("same")
        use = make("page", "def page(n):\n    return read('f0.txt') if n < 9 else n")
        self.quiet(use, *[("page", {"n": n}) for n in range(8)])
        self.quiet(make("size", "def size(path):\n    return len(read(path))"), *[("size", {"path": f"f{i}.txt"}) for i in range(8)])
        self.quiet(py("todo = list(range(9))"), make("one", "def one(n):\n    return 'ok'"), *[py("one(todo.pop()); 'ok'")] * 7)
        self.quiet(make("two", "def two(n):\n    return 'ok'"), py("i = 0"), *[py("i += 1\ntwo(i)")] * 7)

    def test_fixing_and_testing_is_left_alone(self):
        steps = [make("test", "def test():\n    raise ValueError('1 failed in 0.12s')")]
        for i in range(6):
            steps += [py(f"write('a.py', 'x = {i}')"), ("test", {})]
        self.quiet(*steps)

    def test_real_work_that_looks_the_same_is_done(self):
        code = "import sqlite3\ndb = sqlite3.connect('q.db')\ndb.execute('update q set n = n + 1')\ndb.commit()\nprint('ok')"
        first = py("import sqlite3\ndb = sqlite3.connect('q.db')\ndb.execute('create table q (n)')\ndb.execute('insert into q values (0)')\ndb.commit()")
        agent, _ = self.said(first, *[py(code)] * 12, py("print(db.execute('select n from q').fetchone())"), "ok")
        self.assertEqual((self.tries[-1]["output"], agent["failed"]), ("(12,)", False))

    def test_a_child_ends_too(self):
        self.play(py("spawn('look')"), *[WAIT] * 21, "ok")
        self.assertIn("The child agent failed: Stopped, because", self.server.requests[-1]["messages"][-1]["content"])


if __name__ == "__main__":
    unittest.main()
