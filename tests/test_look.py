"""tools/look.py on a small made-up chat."""
import contextlib, io, json, os, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import look


def attempt(note, **more):
    return {"item": {"kind": "try", "tool": "python", "made": False, "event": "ran", "note": note, "code": "sh('ls')",
                     "call": "sh('ls')", "ok": True, "result": "done", "output": "", "seconds": 1, "calls": [], **more}}


CHAT = [
    {"id": "a", "cwd": "/nowhere", "when": 0, "title": "count the apples"},
    {"item": {"kind": "user", "text": "count the apples"}},
    {"item": {"kind": "thought", "text": "Look first.", "seconds": 2, "done": True}},
    attempt("looking", result="True", calls=[{"call": 'ask("may I?")', "name": "ask", "ok": True, "output": "True",
                                              "result": "True"}]),
    attempt("looking again", ok=False, result="a third variant of the same command, not run"),
    attempt("counting", tool="apples", made=True, event="made", version=1, code="def apples():\n    return 3",
            call="apples()", ok=False, result="no basket", seconds=25, source="def apples():\n    return 3"),
    {"item": {"kind": "text", "text": "There are **3** apples.", "seconds": 1, "done": True}},
    {"item": {"kind": "notice", "text": "The model server answered 500", "error": True}},
    {"message": {"role": "assistant", "content": "There are 3 apples."}},
    {"message": {"role": "user", "content": "[from the harness, not the user] No tool was made."}},
    {"messages": [{"role": "user", "content": "[from the harness] The conversation so far was shortened."}]},
    {"item": {"kind": "done", "seconds": 40, "stopped": False, "running": [], "files": []}},
]


class Look(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name).resolve()
        self.home = self.folder / "home"
        (self.home / "sessions").mkdir(parents=True)
        self.path = self.home / "sessions" / "a.jsonl"
        self.path.write_text("".join(json.dumps(row) + "\n" for row in CHAT))

    def run_look(self, *args):
        with contextlib.redirect_stdout(out := io.StringIO()):
            look.main([*args, "--home", str(self.home)])
        return out.getvalue()

    def snapshot(self):
        return {str(p): (p.stat().st_mtime_ns, p.stat().st_size) for p in self.home.rglob("*")}

    def test_list_and_read_without_writing(self):
        before = self.snapshot()
        self.assertRegex(self.run_look(), r"a +\S+ \S+ +1 +1 +1 +40  count the apples")
        text = self.run_look("last")
        for part in ("USER: count the apples", "thought 2.0s", "PROGRAM asked", "answered: True", "GATE",
                     "PROGRAM told the model", "PROGRAM shortened", "PROGRAM ERROR", "model rounds 1",
                     "40 in turns; 27 running; 13 waiting", "tries that failed: 1", "no basket",
                     "endings that say nothing: 1", "took over 20 s: 1", "tools: 1 made, 0 improved, 0 uses"):
            self.assertIn(part, text)
        self.assertEqual(self.snapshot(), before)

    def test_damaged(self):
        with open(self.path, "a") as file:
            file.write('[1]\n{"item": null}\n{"item": {"kind": "try", "calls": 5}}\n{"item": {"kind": "us')
        (self.home / "sessions" / "empty.jsonl").write_text("")
        self.assertIn("damaged lines", self.run_look())
        self.assertIn("3 damaged lines skipped", self.run_look("a"))
        self.assertIn("turns 0", self.run_look("empty"))

    def test_drawn_by_the_program(self):
        events = look.read(self.path)[1]
        m = look.program(ROOT, self.home, True, look.items_of(events), "/nowhere")
        grid = look.screen(m, 80, False)
        text = "\n".join("".join(cell[0] for cell in row) for row in grid)
        self.assertIn("count the apples", text)
        self.assertIn('python("counting")', text)
        self.assertIn("no basket", text)
        self.assertGreater(len(look.screen(m, 80, True)), len(grid))
        self.assertTrue(all("<i " in row for row in look.page(m, grid)))

    def test_no_picture_into_the_home(self):
        with self.assertRaises(SystemExit):
            self.run_look("a", "--picture", str(self.home / "x.png"))

    @unittest.skipUnless(os.path.exists(look.CHROME), "needs Chrome")
    def test_picture(self):
        self.run_look("a", "--picture", str(self.folder / "x.png"))
        self.assertEqual((self.folder / "x.png").read_bytes()[:4], b"\x89PNG")


if __name__ == "__main__":
    unittest.main()
