"""The piece that tells of a new Mono: against a repository on this computer, served over http as any other."""
import functools, http.server, json, os, shutil, subprocess, sys, tempfile, threading, time, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
QUIET = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "a", "GIT_AUTHOR_EMAIL": "a@example.com", "GIT_COMMITTER_NAME": "a", "GIT_COMMITTER_EMAIL": "a@example.com"}


def git(folder, *words):
    done = subprocess.run(["git", "-C", str(folder), *words], capture_output=True, text=True, env={**os.environ, **QUIET})
    if done.returncode:
        raise AssertionError(done.stderr)
    return done.stdout.strip()


class Update(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = tempfile.TemporaryDirectory(ignore_cleanup_errors=os.name == "nt")
        work = Path(cls.base.name).resolve() / "work"
        shutil.copytree(ROOT / "monolith", work / "monolith", ignore=shutil.ignore_patterns("__pycache__"))
        (work / "README.md").write_text("one\n")
        git(work, "init", "-q", "-b", "main"), git(work, "config", "core.autocrlf", "false"), git(work, "add", "."), git(work, "commit", "-q", "-m", "First")

    @classmethod
    def tearDownClass(cls):
        cls.base.cleanup()

    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=os.name == "nt")
        self.addCleanup(folder.cleanup)
        top, old = Path(folder.name).resolve(), {name: os.environ.get(name) for name in QUIET}
        self.addCleanup(lambda: [os.environ.pop(name) if value is None else os.environ.update({name: value}) for name, value in old.items()])
        os.environ.update(QUIET)
        self.work, self.remote, self.copy, self.home, self.asked = top / "work", top / "web/mono.git", top / "copy", top / "home", []
        shutil.copytree(Path(self.base.name) / "work", self.work)
        subprocess.run(["git", "clone", "-q", "--bare", str(self.work), str(self.remote)], check=True)
        asked = self.asked

        class Handler(http.server.SimpleHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                asked.append((self.path, dict(self.headers)))
                super().do_GET()
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Handler, directory=str(top / "web")))
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(lambda: (self.server.shutdown(), self.server.server_close()))
        git(self.remote, "update-server-info")
        subprocess.run(["git", "clone", "-q", f"http://127.0.0.1:{self.server.server_port}/mono.git", str(self.copy)], check=True)
        git(self.copy, "config", "core.autocrlf", "false")
        self.home.mkdir()
        (self.home / "update").write_text("0")
        asked.clear()

    def release(self, name="README.md", text="two\n", subject="Second"):
        (self.work / name).write_text(text)
        git(self.work, "commit", "-q", "-a", "-m", subject), git(self.work, "push", "-q", str(self.remote), "main"), git(self.remote, "update-server-info")

    def start(self, answer="yes", screen=False):
        path = self.copy / "monolith/pieces/loader.py"
        m = type("M", (), {})()
        m.s = {"home": self.home, "shipped": path.parent}
        old, sys.argv = sys.argv, ["mono", "run"]
        out, err, begin = sys.stdout, sys.stderr, (threading.Thread.start, subprocess.Popen.__init__)
        self.addCleanup(lambda: (setattr(sys, "stdout", out), setattr(sys, "stderr", err), setattr(threading.Thread, "start", begin[0]), setattr(subprocess.Popen, "__init__", begin[1])))
        try:
            exec(compile(path.read_text(), str(path), "exec"), space := {"m": m})
            if screen:  # without a terminal: only what is told then
                space["private_terminal"] = lambda s: s.update(screen=True, tty_in=0, tty_out=1, log=None)
            space["loader"](m)
        finally:
            sys.argv, sys.excepthook = old, sys.__excepthook__
        self.questions = []
        m.__dict__["ask"] = lambda text, choices=None: self.questions.append(text) or answer
        return m

    def newer(self):
        return self.start().piece("update").newer()

    def test_newer(self):
        self.assertFalse(self.newer())
        self.assertNotIn("Authorization", self.asked[-1][1])
        self.assertEqual([path for path, _ in self.asked], ["/mono.git/info/refs?service=git-upload-pack"])
        (self.copy / "README.md").write_text("mine\n")
        git(self.copy, "commit", "-q", "-a", "-m", "Mine")
        self.assertFalse(self.newer())  # ahead
        self.release()
        self.assertTrue(self.newer())  # both have something
        git(self.copy, "reset", "-q", "--hard", "HEAD~1")
        self.assertTrue(self.newer())  # behind
        git(self.copy, "fetch", "-q")
        self.assertTrue(self.newer())  # fetched is not taken in
        git(self.copy, "checkout", "-q", "-b", "own")
        self.assertFalse(self.newer())  # a branch that follows none
        git(self.copy, "checkout", "-q", "main"), git(self.copy, "remote", "set-url", "origin", "git@127.0.0.1:x/mono.git")
        self.asked.clear()
        self.assertFalse(self.newer())  # no login is used for this
        self.assertEqual(self.asked, [])

    def test_update(self):
        m = self.start()
        self.assertEqual(m.update(), "Nothing new.")
        self.release(), self.release(text="three\n", subject="Third")
        self.assertEqual(self.start("no").update(), "Nothing was changed.")
        self.assertEqual(git(self.copy, "log", "--format=%s"), "First")
        for word in ("n", "", "later"):
            self.assertEqual(self.start(word).update(), "Nothing was changed.")
        m = self.start("Y")
        self.assertEqual(m.update(), "Updated.")  # nothing of the program: no new start
        self.assertEqual(self.questions, ["New in Mono:\nThird\nSecond\n\nUpdate?"])
        self.assertEqual(git(self.copy, "rev-parse", "HEAD"), git(self.work, "rev-parse", "HEAD"))
        self.assertEqual(m.update(), "Nothing new.")

    def test_pieces_of_ones_own(self):
        (self.home / "pieces").mkdir()
        for name in ("status", "quit"):
            (self.home / f"pieces/{name}.py").write_text((self.copy / f"monolith/pieces/{name}.py").read_text() + "# mine\n")
        self.release("monolith/pieces/status.py", (self.work / "monolith/pieces/status.py").read_text() + "# new\n")
        self.assertEqual(self.start().update(), 'Updated. Quit, then: mono --resume\nYour own status hides the new one. /m.remove("status") takes the new one.')

    def test_a_newer_one_that_is_hidden_is_told_once(self):
        """Also when the update came with git pull; and not at once again after /update has told it."""
        (self.home / "pieces").mkdir()
        own, told = self.home / "pieces/status.py", lambda: [text for text, _ in self.start(screen=True).s["pending"]]
        own.write_text((self.copy / "monolith/pieces/status.py").read_text() + "# mine\n")
        self.assertEqual(told(), [])
        time.sleep(0.05)
        self.release("monolith/pieces/status.py", (self.work / "monolith/pieces/status.py").read_text() + "# new\n"), git(self.copy, "pull", "-q")
        self.assertEqual(told(), ['Your own status hides what an update has brought. /m.remove("status") takes the new one.'])
        self.assertEqual(told(), [])
        time.sleep(0.05)
        self.release("monolith/pieces/status.py", "# newer\n" + (self.work / "monolith/pieces/status.py").read_text())
        self.assertIn("Your own status hides", self.start().update())
        self.assertEqual(told(), [])
        self.assertTrue(own.read_text().endswith("# mine\n"))

    def test_a_history_written_anew(self):
        self.release(), git(self.copy, "pull", "-q")
        git(self.work, "reset", "-q", "--hard", "HEAD~1")
        (self.work / "README.md").write_text("another two\n")
        git(self.work, "commit", "-q", "-a", "-m", "Another"), git(self.work, "push", "-q", "-f", str(self.remote), "main"), git(self.remote, "update-server-info")
        said = self.start().update()
        self.assertRegex(said, r"^1 new, but the history of Mono was written anew\. You lose nothing; take the new one with: git -C .*copy pull --rebase$")
        git(self.copy, "pull", "-q", "--rebase")
        self.assertEqual((self.copy / "README.md").read_text(), "another two\n")

    def test_what_is_in_the_way(self):
        self.release()
        (self.copy / "README.md").write_text("mine\n")
        self.assertRegex(self.start().update(), r"^Nothing was changed\. Your own changes are in the way: README\.md\. Put them aside with: git -C .*copy stash -u$")
        self.assertEqual((self.copy / "README.md").read_text(), "mine\n")
        git(self.copy, "commit", "-q", "-a", "-m", "Mine")
        self.assertRegex(self.start().update(), "^1 new, but this copy has commits of its own")
        self.server.shutdown(), self.server.server_close()
        self.assertRegex(self.start().update(), "^The repository cannot be reached: ")
        self.assertRaises(OSError, self.newer)
        self.server.shutdown = self.server.server_close = lambda: None
        shutil.rmtree(self.copy / ".git", onerror=lambda do, path, _: (os.chmod(path, 0o700), do(path)))
        self.assertRegex(self.start().update(), "is a copy without git")

    def test_it_is_there_only_when_wanted(self):
        m = self.start()
        self.assertIn("update", m.s["base"])
        self.assertNotIn("update", m.s["tools"])  # the model is not told
        source = m.show("update")
        self.assertIn("the version before", m.undo("update") if m.define("update", source + "# mine\n") else "")
        (self.home / "update").unlink()
        m = self.start()
        self.assertNotIn("update", [row["name"] for row in m.pieces()])
        self.assertRaisesRegex(Exception, "--updates yes", m.define, "update", source)
        self.assertNotIn("update", m.s["source"])
        for path in (self.copy / "monolith").rglob("*.py"):  # nothing else speaks of it
            self.assertTrue(path.stem == "update" or "/update" not in path.read_text(), path)

    @unittest.skipIf(os.name == "nt", "a pseudo terminal")
    def test_the_notice(self):
        """After the first picture, on the edge of the box, in no chat; once a day; and not when it was taken out."""
        import fcntl, pty, select, struct, termios
        self.release()
        (self.home / "config.json").write_text(json.dumps({"models": {"one": {"base_url": "http://127.0.0.1:9/v1", "model": "one"}}}))

        def seen(wide, seconds, until=b"\0"):
            fd, there = pty.openpty()
            fcntl.ioctl(there, termios.TIOCSWINSZ, struct.pack("HHHH", 24, wide, 0, 0))
            program = subprocess.Popen([sys.executable, str(self.copy / "monolith")], stdin=there, stdout=there, stderr=there, cwd=self.home, start_new_session=True,
                                       env={**os.environ, "MONOLITH_HOME": str(self.home), "TERM": "xterm-256color"}, preexec_fn=lambda: fcntl.ioctl(0, termios.TIOCSCTTY, 0))
            data, end = b"", time.monotonic() + seconds
            while time.monotonic() < end and until not in data:
                if select.select([fd], [], [], 0.1)[0]:
                    data += os.read(fd, 65536)
            program.terminate()
            while program.poll() is None:  # it closes at once, also while it waits for the next look
                self.assertLess(time.monotonic(), end + 5)
                if select.select([fd], [], [], 0.1)[0]:
                    os.read(fd, 65536)
            os.close(fd), os.close(there)
            return data
        self.assertIn(b"new update dropped. /update", seen(90, 15, b"dropped. /update"))
        self.assertGreater(float((self.home / "update").read_text()), time.time() - 60)
        self.assertEqual(list((self.home / "sessions").glob("*")) if (self.home / "sessions").exists() else [], [])
        count = len(self.asked)
        self.assertNotIn(b"dropped", seen(90, 3))
        self.assertEqual(len(self.asked), count)
        (self.home / "update").write_text("0")
        self.assertIn(b"/update", seen(40, 15, b"/update"))
        (self.home / "update").unlink()
        self.assertNotIn(b"/update", seen(90, 3))
        self.assertFalse((self.home / "update").exists())


if __name__ == "__main__":
    unittest.main()
