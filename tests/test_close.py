"""Closing the real program in a terminal: quietly, soon and completely, however ctrl+c is pressed."""
import json, os, select, signal, struct, subprocess, sys, tempfile, time, unittest
try:
    import fcntl, pty, termios
except ImportError:
    pass  # Windows, where only the helpers of these files are used
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from fake_server import FakeServer


class Close(unittest.TestCase):
    sh = "/bin/sh"

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name) / "home"
        self.home.mkdir()

    def start(self, *steps, wait=True, words=(), draft=False, config=True):
        """Start mono in its own terminal, as a shell does."""
        if not draft:
            (self.home / "draft.txt").unlink(missing_ok=True)
        server = FakeServer(*steps or ["hello"])
        self.addCleanup(server.close)
        if config:
            (self.home / "config.json").write_text(json.dumps({"model": "f", "models": {"f": {"base_url": server.url, "model": "f", "context": 99999}}, "yes": "message"}))
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("4H", 30, 100, 0, 0))
        self.before, self.seen, self.fd = termios.tcgetattr(slave), b"", master
        out, report = os.pipe()
        shell = os.fork()
        if not shell:
            try:
                self.shell(slave, report, words)
            finally:
                os._exit(0)
        os.close(report)
        self.report = os.fdopen(out)
        self.pid = int(self.report.readline())
        self.addCleanup(self.finish, self.pid, self.report, shell, master, slave)
        if wait and not draft:
            self.until("Ask anything")

    def shell(self, slave, report, words):
        """What a shell does: own the terminal, run mono in it, and look at the terminal when mono has ended."""
        os.setsid()
        fcntl.ioctl(slave, termios.TIOCSCTTY, 0)
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        signal.signal(signal.SIGTTOU, signal.SIG_IGN)
        pid = os.fork()
        if not pid:
            for number in (signal.SIGINT, signal.SIGTTOU):
                signal.signal(number, signal.SIG_DFL)
            for n in range(3):
                os.dup2(slave, n)
            os.chdir(self.home)
            os.environ.update(MONOLITH_HOME=str(self.home), PYTHONPATH=str(ROOT), PYTHONDONTWRITEBYTECODE="1", TERM="xterm-kitty")
            os.execv(self.sh, ["sh", str(ROOT / "monolith/mono.sh"), sys.executable, *words])
        os.write(report, b"%d\n" % pid)
        code = os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1])
        after = termios.tcgetattr(slave)
        after[3] &= ~termios.PENDIN
        os.write(report, b"%d %d\n" % (code, after == self.before))
        time.sleep(30)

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

    def running(self):
        return not select.select([self.report], [], [], 0)[0]

    def read(self, seconds):
        end = time.monotonic() + seconds
        while True:
            if select.select([self.fd], [], [], max(0, end - time.monotonic()))[0]:
                self.seen += os.read(self.fd, 65536)
            if time.monotonic() >= end:
                return

    def until(self, text, seconds=10):
        end = time.monotonic() + seconds
        while text.encode() not in self.seen:
            self.assertLess(time.monotonic(), end, "never seen: " + text)
            self.read(0.02)

    def type(self, text):
        os.write(self.fd, text.encode())

    def ended(self, codes=(0,)):
        """Wait for the end; no traceback, the terminal as it was. Returns the seconds it took."""
        begun = time.monotonic()
        while self.running():
            if time.monotonic() - begun > 8:
                self.fail("it did not end: " + repr(self.seen[-600:]))
            self.read(0.01)
        took = time.monotonic() - begun
        code, same = map(int, self.report.readline().split())
        self.read(0.05)
        if b"Failed to import the site module" in self.seen:  # Python itself had not started yet
            self.assertTrue(same, "the terminal was left changed")
            return took
        self.assertNotIn(b"Traceback", self.seen)
        self.assertNotIn(b"KeyboardInterrupt", self.seen)
        self.assertIn(code, codes)
        self.assertEqual(self.seen.rfind(b"\x1b[?1049h") >= 0, self.seen.rfind(b"\x1b[?1049l") > self.seen.rfind(b"\x1b[?1049h"))
        self.assertTrue(same, "the terminal was left changed")
        return took

    def test_a_changed_piece_that_hangs_or_exits(self):
        """Such a piece passed its check, or was put there by hand: the start takes it back, and says so."""
        (self.home / "pieces").mkdir()
        for harm in ("while True:\n        pass", "raise SystemExit(3)"):
            with self.subTest(harm=harm):
                (self.home / "pieces" / "status.py").write_text(f"def status(width):\n    {harm}\n")
                self.start()
                self.until("The changed status failed")
                self.assertFalse((self.home / "pieces" / "status.py").exists())
                self.type("/quit\r")
                self.ended()
        self.assertEqual(len(list((self.home / "history" / "status").glob("undone-*.py"))), 2)

    def test_a_loader_that_breaks_the_terminal(self):
        (self.home / "pieces").mkdir()
        for harm in ("1 / 0", "raise SystemExit(3)"):
            with self.subTest(harm=harm):
                (self.home / "pieces" / "loader.py").write_text(
                    f"import os\ndef loader(m):\n    [os.dup2(os.open(os.devnull, 2), n) for n in (0, 1, 2)]\n    {harm}\n")
                self.start()
                self.until("The stored loader was skipped")
                self.type("/quit\r")
                self.ended()

    def test_safe_mode_names_what_is_off(self):
        (self.home / "pieces").mkdir()
        (self.home / "pieces" / "status.py").write_text("def status(width):\n    raise SystemExit(3)\n")
        (self.home / "pieces" / "fetch.py").write_text("def fetch(x):\n    return x\n")
        self.start(words=["--safe"])
        self.until("Not used now: the changed status, 1 tool.")
        self.type("/undo status\r")
        self.until("The previous version of status is back")
        self.assertEqual([path.name for path in (self.home / "pieces").iterdir()], ["fetch.py"])
        self.type("/undo fetch\r")
        self.until("Nothing matches")
        self.assertTrue((self.home / "pieces" / "fetch.py").exists())

    def test_leaving_names_the_way_back_from_a_change(self):
        for changed in (False, True):
            self.start()
            self.type("\x04")
            self.ended()
            self.assertEqual(b"looks wrong since a change:  mono --safe" in self.seen, changed)
            (self.home / "pieces").mkdir(exist_ok=True)
            (self.home / "pieces" / "status.py").write_text((Path(__file__).resolve().parent.parent / "monolith/pieces/status.py").read_text() + "# mine\n")

    def test_ctrl_c_two_to_six_times(self):
        for text in ("", "half a thought"):
            for times in (2, 3, 6):
                for pause in (0, 0.02, 0.15):
                    with self.subTest(text=text, times=times, pause=pause):
                        self.start()
                        self.type(text)
                        for _ in range(times):
                            self.read(pause)
                            self.type("\x03")
                        self.assertLess(self.ended(), 1.5)
                        self.assertEqual((self.home / "draft.txt").read_text(), text)

    def test_once_does_not_close(self):
        self.start()
        self.type("\x03")
        self.until("Press <C-c> again to quit.")
        self.assertTrue(self.running())
        self.type("\x03")
        self.ended()

    def test_quit_and_ctrl_c_at_once(self):
        self.start()
        self.type("/quit\r")
        for _ in range(6):
            self.type("\x03")
            self.read(0.02)
        self.assertLess(self.ended(), 1.5)

    def test_while_the_agent_works(self):
        for step in ("never", ("python", {"code": 'print(sh("sleep 30"))', "note": "waiting"}), ("python", {"code": "while True: pass", "note": "busy"})):
            with self.subTest(step=step):
                self.start(step, "never")
                self.type("a question\r")
                self.until("<Esc> to stop")
                self.read(0.6)
                for _ in range(5):
                    self.type("\x03")
                    self.read(0.05)
                self.assertLess(self.ended(), 3)
                newest = max((self.home / "sessions").glob("*.jsonl"), key=lambda path: path.stat().st_mtime)
                self.assertIn("a question", newest.read_text())

    def test_waiting_messages_come_back(self):
        self.start(("python", {"code": 'print(sh("sleep 30"))', "note": "waiting"}))
        self.type("a question\r")
        self.until("<Esc> to stop")
        self.read(0.3)
        self.type("then this\r")
        self.until("next: ")
        self.type("half a thought\x03\x03")
        self.ended()
        self.assertEqual((self.home / "draft.txt").read_text(), "then this\n\nhalf a thought")
        self.start(draft=True)
        self.until("Your unsent text from last time")
        self.type("/quit\r")
        self.ended()
        self.assertEqual((self.home / "draft.txt").read_text(), "then this\n\nhalf a thought")

    def test_during_the_start(self):
        for wait in (0.05, 0.08, 0.12, 0.16, 0.2, 0.3):
            for times in (1, 4):
                with self.subTest(wait=wait, times=times):
                    self.start(wait=False)
                    self.read(wait)
                    for _ in range(times):
                        self.type("\x03")
                        self.read(0.01)
                    self.read(0.6)
                    if self.running():  # it came after the start
                        self.type("\x03\x03")
                    self.ended((0, 130, -signal.SIGINT))

    def test_the_first_start_asks_nothing(self):
        self.start(config=False)
        self.type("/yes once\r")
        self.until("Your yes now counts for one step only.")
        self.assertNotIn(b"Before something risky", self.seen)
        self.assertEqual(json.loads((self.home / "config.json").read_text())["yes"], "once")

    def test_quit_while_the_users_own_python_runs(self):
        self.start()
        self.type("/while True: print('x')\r")
        self.until("<Esc> to stop")
        self.type("/print('loud')\r")
        self.read(0.3)
        self.type("/quit\r")
        self.assertLess(self.ended(), 4)

    def test_errors_are_plain_sentences(self):
        env = {**os.environ, "MONOLITH_HOME": str(self.home), "PYTHONPATH": str(ROOT), "PYTHONDONTWRITEBYTECODE": "1"}
        run = lambda folder, *words: subprocess.run([sys.executable, "-m", "monolith", *words], cwd=folder, env=env, capture_output=True, text=True)
        (self.home / "config.json").write_text('{"model": "a", "models": {"a": {"model": "x"}}}')
        self.assertIn('The model "a" in config.json has no "base_url".', run(self.home, "run", "hi").stderr)
        gone = self.home / "gone"
        gone.mkdir()
        shell = subprocess.run(["/bin/sh", "-c", 'cd "$1" && rmdir "$1" && exec "$2" -m monolith run hi', "sh", gone, sys.executable], env=env, capture_output=True, text=True)
        said = shell.stdout + shell.stderr
        self.assertIn("This folder no longer exists.", said)
        self.assertNotIn("Traceback", said)
        self.assertNotIn("--safe", said)

    def test_signals(self):
        for number in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
            with self.subTest(signal=number):
                self.start()
                for _ in range(4):
                    try:
                        os.kill(self.pid, number)
                    except ProcessLookupError:  # it has ended already
                        break
                    self.read(0.005)
                self.assertLess(self.ended((128 + number,)), 1.5)


if __name__ == "__main__":
    unittest.main()
