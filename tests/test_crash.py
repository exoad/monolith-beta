"""The program is ended by force, or its line is slow: the terminal is given back, the chat is whole, no code is seen."""
import json, os, re, select, signal, subprocess, sys, time, unittest, unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import test_close, test_core

EVIL = "a\x1b[31mb\x1b]0;title\x07c\x9b32md\x1b[?1049he\x1bPq\x1b\\f\x1b(0g\x08\x00h\x1b"
PATH = EVIL.replace("\x00", "")
CODE = re.compile(r"\x1b\[[0-9;:<>=?]*[ -/]*[@-~]|\x1b[\]P][^\x1b\x07]*(?:\x1b\\|\x07)|\x18\x1b\\")


def left_on(seen):
    """The modes that were switched on and not off again, in the order of the bytes."""
    on = {}
    for a, mode, b in re.findall(rb"\x1b\[\?(\d+)([hl])|\x1b\[([<>]1?u|>4;[02]m|[06] q)", seen):
        if a:
            normal = b"h" if a in (b"25", b"7") else b"l"
            on[a] = mode != normal
        else:
            on[{b"u": b"kitty", b"m": b"keys", b"q": b"caret"}[b[-1:]]] = b not in (b"<u", b">4;0m", b"0 q")
    return {mode for mode, is_on in on.items() if is_on}


def picture(seen, w=100, h=30):
    """What a terminal shows after these bytes: [(character, colors)] by row. Fails on text that is no text."""
    rows, x, y, pen, at = [[(" ", "")] * w for _ in range(h)], 0, 0, "", 0
    text = seen.decode("utf-8")
    while at < len(text):
        found = CODE.match(text, at)
        if found:
            code, at = found[0], found.end()
            if code.endswith("H") and code[2:3].isdigit():
                y, x = (int(n) - 1 for n in code[2:-1].split(";"))
            elif code.endswith("G"):
                x = int(code[2:-1]) - 1
            elif code.endswith("m") and code[2] != ">":
                pen = code
            elif code == "\x1b[2J":
                rows = [[(" ", "")] * w for _ in range(h)]
            continue
        assert text[at].isprintable(), (at, text[at:at + 40])
        rows[y][min(x, w - 1)] = text[at], pen
        x, at = x + 1, at + 1
    return rows


class Crash(unittest.TestCase):
    setUp, start, shell = (test_close.Close.__dict__[name] for name in ("setUp", "start", "shell"))
    running, read, until, type = (test_close.Close.__dict__[name] for name in ("running", "read", "until", "type"))

    def finish(self, mono, report, shell, master, slave):
        for pid in (mono, shell):
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
        while not os.waitpid(shell, os.WNOHANG)[0]:  # its end waits until all that was written is read
            if select.select([master], [], [], 0.02)[0]:
                os.read(master, 65536)
        report.close(), os.close(master), os.close(slave)

    def child(self):
        rows = subprocess.run(["/bin/ps", "-axo", "pid=,ppid=,command="], capture_output=True, text=True).stdout.splitlines()
        return next(int(r.split()[0]) for r in rows if int(r.split()[1]) == self.pid and "monolith" in r)

    def over(self, code, says=None):
        end = time.monotonic() + 10
        while self.running():
            self.assertLess(time.monotonic(), end, self.seen[-300:])
            self.read(0.02)
        self.read(0.1)
        self.assertEqual(self.report.readline().split(), [str(code), "1"])  # and the terminal is as before
        self.assertEqual(left_on(self.seen), set())
        after = CODE.sub("", self.seen[self.seen.rindex(b"\x1b[?1049l"):].decode())
        if says:
            chat = max((self.home / "sessions").glob("*.jsonl"), key=lambda path: path.stat().st_mtime).stem
            self.assertEqual(after.strip(), f"Monolith was ended by {says}. The chat is saved: mono --resume {chat}")
        else:
            self.assertNotIn("ended by", after)

    def ask(self, code):
        self.start(("python", {"code": code, "note": "list selectors"}))
        self.type("go on\r")

    def test_the_code_crashes(self):
        for code, number in (("import ctypes; ctypes.string_at(0)", 139), ("import os; os.abort()", 134), ("import os; os._exit(3)", 3)):
            with self.subTest(code=code):
                self.ask(code)
                self.over(number, "the code it ran" if number == 3 else "a crash in the code it ran")

    def test_killed(self):
        words = "the system, for lack of memory, or by kill -9"
        for when in ("idle", "program", "stopped", "undo"):
            with self.subTest(when=when):
                self.ask("print(sh('sleep 30'))" if when == "program" else "print(1)")
                self.until("<Esc> to stop" if when == "program" else "done")
                self.read(0.5)
                child = self.child()
                if when == "stopped":
                    os.kill(child, signal.SIGSTOP)
                if when == "undo":
                    self.type("abc\x1a")
                    self.read(0.1)
                os.kill(child, signal.SIGKILL)
                self.over(137, words)

    def test_the_parent_is_killed(self):
        self.start()
        child = self.child()
        os.kill(self.pid, signal.SIGKILL)
        end = time.monotonic() + 5
        while time.monotonic() < end:
            self.read(0.05)
            try:
                os.kill(child, 0)
            except ProcessLookupError:
                break
        else:
            self.fail("it is left behind")
        self.assertEqual(left_on(self.seen), set())

    def test_no_program_reaches_the_terminal(self):
        self.ask("""import os, subprocess
for run in (os.system, sh, lambda x: os.popen(x).read(), lambda x: subprocess.run(x, shell=True)):
    run("printf 'LE''AK' > /dev/tty; printf 'LE''AK' >&2")
""")
        self.until("done")
        self.type("/quit\r")
        self.over(0)
        self.assertEqual(self.seen.count(b"LEAK"), 0)

    def test_a_normal_end(self):
        self.start()
        self.type("/quit\r")
        self.over(0)

    def test_the_run_that_crashed_is_in_the_chat(self):
        steps = [{"index": 0, "id": "c1", "function": {"name": "python", "arguments": json.dumps({"code": "print('first')"})}},
                 {"index": 1, "id": "c2", "function": {"name": "python", "arguments": json.dumps({"code": "import os; os.abort()", "note": "dangerous"})}},
                 {"index": 2, "id": "c3", "function": {"name": "python", "arguments": json.dumps({"code": "print('third')"})}}]
        self.start(test_close.sys.modules["fake_server"].rows({"choices": [{"delta": {"tool_calls": steps}}]}))
        self.type("go on\r")
        self.over(134, "a crash in the code it ran")
        with unittest.mock.patch.dict(os.environ):
            m = test_core.boot(self.home)
            for again in range(2):  # the second time from what the first has saved
                agent = m.new_agent(resume=True)
                self.assertEqual([x["result"] for x in agent["items"] if x["kind"] == "try"], ["first", "crashed"])
                results = [x["content"] for x in agent["messages"] if x["role"] == "tool"]
                self.assertEqual((results[0], results[2], len(results)), ("first", "Not run.", 3))
                self.assertIn("a program of its own", results[1])
                self.assertEqual(str(agent["messages"]).count("a program of its own"), 1)
                m.session(agent)
            m.s["ui"] = {"open": set()}
            row = next(r for r in m.transcript(80) if "crashed" in str(r["spans"]))
            self.assertIn(["crashed", "error bold"], [s[:2] for s in row["spans"]])

    def test_a_slow_line(self):
        words = "\n".join(f"- **line {i}** ünd `code {i}` " + "word " * 12 for i in range(200))
        self.start(words)
        self.type("go on\r")
        self.until("line 199", 20)
        for wheel in range(40):  # nobody reads the terminal now, for longer than a pass may take
            self.type("\x1b[<%d;20;10M" % (64 + wheel // 5 % 2))
            time.sleep(0.02)
        self.type("not lost")
        time.sleep(7)
        self.assertEqual((self.home / "draft.txt").read_text(), "not lost")  # the keys do not wait for the line
        for _ in range(60):
            if select.select([self.fd], [], [], 0)[0]:
                self.seen += os.read(self.fd, 300)
            time.sleep(0.02)
        self.read(2)
        shown = picture(self.seen)
        self.assertIn("not lost", "".join(c for c, _ in shown[-2]))
        self.assertNotIn("The screen had an error", self.seen.decode())
        import fcntl, struct, termios
        for rows in (29, 30):  # drawn anew
            fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("4H", rows, 100, 0, 0))
            os.kill(self.child(), signal.SIGWINCH)
            self.read(0.7)
        self.assertEqual(shown[-3:], picture(self.seen)[-3:])
        self.type("\x03\x03")
        self.over(0)

    def test_no_code_reaches_the_terminal(self):
        env = {**os.environ, "MONOLITH_HOME": str(self.home), "PYTHONPATH": str(ROOT), "PYTHONDONTWRITEBYTECODE": "1"}
        run = lambda *words: subprocess.run([sys.executable, *words], cwd=self.home, env=env, capture_output=True, timeout=60)
        code = f"import os, subprocess\nos.system('printf \"\\\\033[31mX\"; printf Y > /dev/tty')\nsubprocess.run(['printf', '\\\\033[32mZ'])\nprint({EVIL!r})\nraise ValueError({EVIL!r})"
        server = test_close.FakeServer(("python", {"code": code, "note": EVIL}), EVIL + " ok")
        self.addCleanup(server.close)
        (self.home / "config.json").write_text(json.dumps({"model": "f", "models": {"f": {"base_url": server.url, "model": "f", "context": 99999}}}))
        (self.home / "pieces").mkdir()
        (self.home / "pieces" / "evil.py").write_text(f"def evil():\n    return 1\nevil.__doc__ = {EVIL!r}\n")
        (self.home / "a\x1b[31mb").write_text("old")
        chat = self.home / "sessions" / "2026\x1b[31m.jsonl"
        chat.parent.mkdir()
        chat.write_text(json.dumps({"id": EVIL, "cwd": PATH, "when": 1, "title": EVIL}) + "\n" + "".join(json.dumps({"item": x}) + "\n" for x in (
            {"kind": "user", "text": EVIL, "n": 1}, {"kind": "text", "text": EVIL, "n": 2}, {"kind": EVIL, "n": 3},
            {"kind": "try", "event": "ran", "tool": EVIL, "call": EVIL, "note": EVIL, "code": EVIL, "output": EVIL, "result": EVIL, "n": 4})))
        kept = self.home / "kept" / PATH / "1798000000000000" / "x"
        kept.mkdir(parents=True)
        (kept / "a\x1b[31mb").write_text("old")
        for words in (["run", "go on"], ["pieces"], ["undo", PATH], ["remove", "evil"], ["restore"], ["restore", "a"], ["run", "--resume", "20261226-\x1b[31m", "x"]):
            with self.subTest(words=words):
                done = run("-m", "monolith", *words)
                self.assertNotRegex((done.stdout + done.stderr).decode(), r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")
                if words[0] == "run" and len(words) == 2:
                    self.assertEqual(done.stdout.decode().strip(), "abcdefgh ok", done.stdout.decode())
        for words in ([], [chat.stem], [chat.stem, "--full"]):
            with self.subTest(look=words):
                done = run(str(ROOT / "tools" / "look.py"), "--home", str(self.home), *words)
                self.assertNotRegex((done.stdout + done.stderr).decode(), r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")
                self.assertIn(b"abcdefgh", done.stdout)

    def test_no_code_on_the_screen(self):
        with unittest.mock.patch.dict(os.environ):
            m = test_core.boot(self.home)
            m.s["ui"], agent = {}, m.new_agent()
            call = {"call": EVIL, "name": EVIL, "result": EVIL, "ok": False, "running": False, "output": EVIL, "latest": EVIL, "diff": {"path": PATH, "add": 1, "del": 0, "rows": [[1, "+", EVIL]]}, "seconds": 1}
            for item in ({"kind": "user", "text": EVIL}, {"kind": "thought", "text": EVIL, "done": True, "seconds": 2}, {"kind": "text", "text": f"# {EVIL}\n\n{EVIL}\n\n```py\n{EVIL}\n```\n\n| {EVIL} | b |\n|---|---|\n| {EVIL} | 2 |", "done": True},
                         {"kind": "notice", "text": EVIL, "error": True}, *({**m.piece("attempt").blank(agent), "running": False, "call": EVIL, "note": EVIL, "code": code, "output": EVIL, "result": EVIL, "calls": [call]} for code in (EVIL, "print(1)")),
                         {"kind": "done", "seconds": 1, "files": [{"path": PATH, "add": 1, "del": 0, "rows": [[1, "+", EVIL]]}], "running": [EVIL], "kept": EVIL}):
                m.touch(item, agent)
            agent.update(cwd="/" + PATH, model=EVIL, queue=[EVIL], question={"text": EVIL, "kind": "", "choices": [EVIL, "b"]})
            sent, m.s["tty_out"] = os.pipe()
            self.addCleanup(os.close, sent)
            for _ in range(5):
                grid, caret = m.frame("draw", 100, 120)
                m.s["ui"]["open"] |= {r["act"][1] for r in m.s["ui"]["rows_now"] or () if r.get("act") and r["act"][0] == "open"}
            text = "\n".join("".join(cell[0] for cell in row) for row in grid)
            self.assertNotRegex(text, r"[\x00-\x09\x0b-\x1f\x7f-\x9f]")
            self.assertIn("abcdefgh", text)
            self.assertNotRegex(text, r"\[31m|\[\?1049h|0;title", text)


if __name__ == "__main__":
    unittest.main()
