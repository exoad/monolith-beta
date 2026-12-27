"""What happens to calls that a model wrote badly. Code that may not run would leave the file `ran`."""
import json, sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_core
from fake_server import rows
from test_core import make, py

RUN = {"code": "open('ran', 'a').write('x')", "note": "n"}
SENT = json.dumps(RUN)


def raw(name, sent, end="tool_calls"):
    """A call as the server sends it; without an end the connection closes in the middle."""
    call = {"index": 0, "id": "c", "function": {"name": name, "arguments": sent}}
    return choices({"tool_calls": [call]}, end=end)


def choices(*deltas, end="stop"):
    sent = [{"choices": [{"delta": delta}]} for delta in deltas]
    return rows(*sent, {"choices": [{"delta": {}, "finish_reason": end}]}) if end else rows(*sent, end="")


class Calls(unittest.TestCase):
    setUp, play = test_core.Core.setUp, test_core.Core.play

    def ran(self):
        mark = Path("ran")
        count = len(mark.read_text()) if mark.exists() else 0
        mark.unlink(missing_ok=True)
        return count

    def told(self):
        """The last thing the model was told; everything sent back must be JSON that a strict server takes."""
        for request in self.server.requests:
            for message in request["messages"]:
                self.assertNotIn("cut", message)
                for call in message.get("tool_calls", []):
                    self.assertIsInstance(json.loads(call["function"]["arguments"]), dict)
        return self.server.requests[-1]["messages"][-1]["content"]

    def notices(self, agent):
        return [i["text"] for i in agent["items"] if i["kind"] == "notice"]

    def test_certain_ones_run_once(self):
        fenced = {**RUN, "code": f"```python\n{RUN['code']}\n```"}
        for step in (raw("python", SENT), raw("python", SENT.replace("('ran'", "(\n'ran'")), raw("python", json.dumps(SENT)),
                     raw("python", RUN), raw("Python", SENT), raw("functions.python", SENT), ("python", fenced)):
            with self.subTest(step=step):
                agent, tries = self.play(step, "ok")
                self.assertEqual((self.ran(), len(tries), tries[0]["ok"]), (1, 1, True), tries)
                self.assertEqual([i["text"] for i in agent["items"] if i["kind"] == "text"], ["ok"])
                self.assertEqual(self.notices(agent), [])
                self.told()

    def test_broken_ones_do_not_run_and_are_seen(self):
        for step, words in (
                (raw("python", SENT[:30], "length"), "cut off at the output limit after 30 characters"),
                (raw("python", SENT, "length"), "cut off at the output limit"),
                (raw("python", SENT[:-1]), "near"), (raw("python", SENT[:30]), "Unterminated string"),
                (raw("python", SENT.replace("'", '"')), 'near {"code": "open("ran"'),
                (raw("python", SENT.replace("'x'", r"'\d'")), r"Invalid \escape near"),
                (raw("python", "[1]"), "not a JSON object"), (raw("python", ""), "python needs code"),
                (raw("python", json.dumps({"command": RUN["code"]})), "python needs code"),
                (raw("python", json.dumps({"code": [RUN["code"]]})), "python needs code"),
                (raw("make", json.dumps({"code": "def a():\n    pass"})), "make needs name"),
                (raw("pythn", SENT), "There are: make, python"), (raw("turn", SENT), "There is no tool")):
            with self.subTest(step=step):
                agent, tries = self.play(step, "ok")
                self.assertEqual((self.ran(), [t["ok"] for t in tries]), (0, [False]))
                self.assertIn(words, self.told())
                self.assertIn(tries[0]["result"].rstrip("…"), tries[0]["output"])
                self.assertEqual((len(self.server.requests), agent["items"][-2]["text"]), (2, "ok"))

    def test_only_the_last_call_was_cut(self):
        two = [{"tool_calls": [{"index": i, "id": f"c{i}", "function": {"name": "python", "arguments": sent}}]}
               for i, sent in enumerate((SENT, SENT[:30]))]
        _, tries = self.play(choices(*two, end="length"), "ok")
        self.assertEqual((self.ran(), [t["ok"] for t in tries]), (1, [True, False]))
        self.told()

    def test_the_owner_sees_the_broken_call(self):
        agent, _ = self.play(raw("python", SENT[:-20], "length"), "ok")
        ui = self.m.s["ui"] = {"open": set(), "path": []}
        rows = "\n".join("".join(s[0] for s in r["spans"]) for r in self.m.transcript(100))
        self.assertIn("python(…)", rows)
        self.assertIn("cut off at the output limit", rows)
        self.assertNotIn("open('ran'", rows)
        ui["open"] = {("out", e["id"]) for i in agent["items"] if i["kind"] == "try" for e in self.m.piece("entry").entries(i, ())}
        self.assertIn("open('ran'", "\n".join("".join(s[0] for s in r["spans"]) for r in self.m.transcript(100)))

    def test_a_closed_connection_runs_no_half_call(self):
        agent, tries = self.play(raw("python", SENT, None), "ok")
        self.assertEqual((self.ran(), tries, agent["items"][-2]["text"]), (0, [], "ok"))
        self.assertIn("broke off", self.notices(agent)[0])

    def test_near_names_are_not_guessed(self):
        both = [make(n, f"def {n}():\n    open('ran', 'a').write('x')") for n in ("Get", "get")]
        _, tries = self.play(*both, ("GET", {}), ("gett", {}), ("get", {}), "ok")
        self.assertEqual(([t["ok"] for t in tries], self.ran()), ([True, True, False, False, True], 1))

    def test_text_that_looks_like_a_call_is_only_text(self):
        for text in (f'<tool_call>\n{{"name": "python", "arguments": {SENT}}}\n</tool_call>', "```python\nsh('ls')\n```",
                     "<tool_call>" * 4000):
            agent, tries = self.play(text, "never")
            self.assertEqual((self.ran(), tries, agent["items"][-2]["text"], len(self.server.requests)), (0, [], text, 1))

    def test_another_agent_gives_back_what_it_wrote(self):
        _, tries = self.play(py("print(spawn('a'))"), choices({"content": "Half of the report"}, end="length"), "ok")
        self.assertRegex(tries[0]["output"], r"^Half of the report\n\nThe child agent failed: This answer is cut off")


if __name__ == "__main__":
    unittest.main()
