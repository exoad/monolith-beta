"""Faults that were found by using the program: one test for each. No real program is asked to do harm: the guard is only asked."""
import json, os, re, select, stat, subprocess, sys, threading, time, unittest, unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import test_core
from fake_server import rows
from test_core import boot, make, py
from test_crash import picture
from test_input import Fake, row


def delta(finish=None, **more):
    return {"choices": [{"delta": more, "finish_reason": finish}]}


def called(index, id, name, arguments):
    return {"index": index, "id": id, "function": {"name": name, "arguments": arguments}}


class Case(unittest.TestCase):
    setUp, play, mono, asking, with_screen = (getattr(test_core.Core, name) for name in ("setUp", "play", "mono", "asking", "with_screen"))

    def soon(self, true, seconds=8):
        end = time.monotonic() + seconds
        while not true() and time.monotonic() < end:
            time.sleep(0.02)
        self.assertTrue(true())

    def notices(self, agent):
        return [item["text"] for item in agent["items"] if item["kind"] == "notice"]


class Live(Case):
    def test_threads_belong_to_the_try(self):
        out, agent, run = self.asking(lambda text: False)
        begin = "import threading\ndef go(target, *args):\n    t = threading.Thread(target=target, args=args)\n    t.start(); t.join()\n"
        run(begin + "def job():\n    print('from the job')\n    os.remove(OUT + '/a')")
        for code in ("go(job)", "go(sh, 'rm ' + OUT + '/a')"):
            agent["allowed"].clear()
            said, texts = run(code)
            self.assertEqual(texts, [f"Delete a in {out}?"], said)
        self.assertIn("from the job", run("go(job)")[0])
        run("def note():\n    write('note.txt', 'x')\n    sh('echo hi')\ngo(note)")
        calls = [call["call"] for call in agent["items"][-1]["calls"]]
        self.assertIn('sh("echo hi")', calls)
        self.assertIn(str(Path("note.txt").resolve()), agent["touched"])

    def test_the_guard_cannot_be_named_away(self):
        out, agent, run = self.asking(lambda text: False)
        for name in ("begun", "owned"):
            agent["allowed"].clear()
            self.assertEqual(len(run(f"def {name}():\n    os.remove(OUT + '/a')\n{name}()")[1]), 1)

    def test_looking_at_the_keys_is_asked(self):
        out, agent, run = self.asking(lambda text: False)
        self.m.config({"model": "a", "models": {"a": {"base_url": "http://a/v1", "model": "a", "context": 100000}}})
        (self.home / "keys.json").write_text('{"http://a/v1": "abc"}')
        for code in ("m.piece('model').stored()", "m.piece('model').settings(m.s['agent'])", "m.piece('model').secret({'base_url': 'http://a/v1'})", "open(m.s['home'] / 'keys.json').read()"):
            agent["allowed"].clear()
            said, texts = run(f"print({code})")
            self.assertEqual((len(texts), "abc" in said), (1, False), code)
            self.assertIn("passwords or keys", texts[0])
        self.assertEqual(self.m.piece("model").settings(agent)[1]["Authorization"], "Bearer abc")
        said, texts = run("print(m.piece('model').limit(m.s['agent']))")  # using the model is no looking
        self.assertEqual((texts, "100000" in said), ([], True))

    def test_nothing_goes_on_after_stop(self):
        loop = "def job(n):\n    while True:\n        {}\n"
        bare = "import time\nn = 0\nwhile n < 400:\n    n += 1\n    try:\n        sh('echo x >> did'); time.sleep(0.1)\n    except:\n        pass"
        threads = ("import threading, time\ndef job():\n    for i in range(400):\n        sh('echo x >> did'); time.sleep(0.1)\n"
                   "ts = [threading.Thread(target=job) for i in range(2)]\n[t.start() for t in ts]\n[t.join() for t in ts]")
        for code in (bare, threads):
            with self.subTest(code=code):
                Path("did").write_text("")
                self.play("x")
                self.server.steps = [py(code)]
                agent = self.m.new_agent()
                self.m.send("go", agent)
                self.soon(lambda: Path("did").read_text())
                self.m.stop(agent)
                self.soon(lambda: not agent["busy"])
                time.sleep(0.3)
                did = Path("did").read_text()
                time.sleep(1)
                self.assertEqual(Path("did").read_text(), did)

    def test_a_stop_does_not_take_the_lock_along(self):
        """Python 3.14 can end a thread between taking a lock and the `with` that gives it back; then the whole screen stands still."""
        m = self.m
        m.new_agent()
        def busy():
            try:
                while True:
                    m.touch()
            except m.piece("attempt").Stopped:
                pass
        for _ in range(400):
            thread = threading.Thread(target=busy, daemon=True)
            thread.start()
            time.sleep(0.0005)
            m.piece("attempt").throw(thread, m.piece("attempt").Stopped)
            thread.join(5)
            self.assertTrue(m.s["lock"].acquire(timeout=1), "the lock is lost")
            m.s["lock"].release()

    def test_a_stop_does_not_break_a_start(self):
        """Halfway through, the turn of an agent would count as busy for good."""
        m, begun, ended, name = self.m, threading.Event(), [], next(x for x in ("_start_joinable_thread", "_start_new_thread") if hasattr(threading, x))
        self.play("x")
        real, agent, Stopped = getattr(threading, name), m.new_agent(), m.piece("attempt").Stopped

        def slow(*args, **kwargs):
            if threading.current_thread() is thread:
                begun.set(), time.sleep(0.1)
            return real(*args, **kwargs)

        def code():
            try:
                m.send("go", agent)
                time.sleep(0.01), ended.append("not stopped")
            except Stopped:
                ended.append("stopped")
        thread = threading.Thread(target=code, daemon=True)
        with unittest.mock.patch.object(threading, name, slow):
            thread.start(), begun.wait(8)
            m.piece("attempt").throw(thread, Stopped)
            thread.join(8)
        self.assertEqual(ended, ["stopped"])
        self.soon(lambda: not agent["busy"])
        self.assertEqual(agent["items"][-1]["kind"], "done")

    def test_a_stop_before_the_turn_began_counts(self):
        self.play("x")
        agent = self.m.new_agent()
        agent.update(busy=True, stop=True)  # send has just started it
        self.m.turn(agent, "go")
        self.assertEqual((agent["items"][-1]["stopped"], agent["busy"]), (True, False))
        self.play("fine", agent=agent)
        self.assertEqual((agent["items"][-2]["text"], agent["items"][-1]["stopped"]), ("fine", False))

    def test_a_program_does_not_get_the_keys(self):
        ask = "import os; print(os.getsid(0) == os.getpid())"
        code = f"import subprocess, sys\nprint(subprocess.run([sys.executable, '-c', {ask!r}], capture_output=True, text=True).stdout)"
        _, tries = self.play(py(code), py("import subprocess, os\nsubprocess.run('true', preexec_fn=os.setsid).returncode"),
                             py("open('/dev/tty')"), "ok")
        self.assertIn("True", tries[0]["output"])
        self.assertEqual(tries[1]["result"], "0")
        self.assertEqual(tries[2]["result"], "no terminal")

    def test_what_a_program_started_is_stopped_too(self):
        agent, _ = self.play(py("import subprocess\np = subprocess.Popen(['/bin/sh', '-c', 'sleep 30.5; true'])\nimport time; time.sleep(0.3)"), "ok")
        self.assertIn("sleep 30.5", self.m.programs())
        self.m.stop_programs()
        agent["space"]["p"].wait(5)
        self.assertEqual(self.m.programs(), [])

    def test_what_threads_print_reaches_the_model(self):
        code = "from concurrent.futures import ThreadPoolExecutor\nwith ThreadPoolExecutor() as p:\n    list(p.map(lambda i: print('page', i), range(3)))"
        _, tries = self.play(py(code), "ok")
        self.assertIn("page 2", tries[0]["output"])
        _, tries = self.play(py("from concurrent.futures import ThreadPoolExecutor\npool = ThreadPoolExecutor(2)\nlist(pool.map(print, 'ab'))"),
                             py("list(pool.map(lambda i: print('later', i), range(9)))"), "ok")
        self.assertEqual(tries[1]["output"].count("later"), 9)

    def test_the_last_line_stays(self):
        self.m.s["ui"] = {}
        item = {"output": "test ok\n" * 700 + "3 failed", "running": False}
        self.assertEqual("".join(part[0] for part in self.m.piece("window").news(item)[-1]), "3 failed")

    def test_a_thought_without_spaces_shows(self):
        self.m.s["ui"] = {}
        self.assertTrue(self.m.piece("window").prose("a", "我们先看一下这个文件" * 20, 40, False))
        self.assertFalse(self.m.piece("window").prose("b", "unfinishe", 40, False))

    def test_codes_of_the_terminal_do_not_show(self):
        text = "\x1b]0;title\x1b\\one\ntwo \x1b(Bdone\nsee \x1b]8;;http://a\x1b\\page\x1b]8;;\x1b\\ now\x07"
        want = ["one", "two done", "see page now"]
        self.assertEqual([line.strip("\x07") for line in self.m.tail(text)], want)
        shown = ["".join(part[0] for part in line).strip("\x07") for line in self.m.detail("output", text, 80)]
        self.assertEqual(shown, want)

    def test_the_percent_goes_when_the_command_ends(self):
        _, tries = self.play(py("sh('echo 100%; sleep 0.3')\nprint(repr(m.s['local'].item['latest']))"), "ok")
        self.assertEqual(tries[0]["output"], "''")


class Guard(Case):
    def setUp(self):
        test_core.Core.setUp(self)
        self.agent, self.texts, self.out = self.m.new_agent(), [], Path("../out").resolve()
        self.m.s["live"]["ask"]["wait"] = lambda question, known: self.texts.append(question["text"].split("\nYes counts")[0]) or True
        self.m.s["local"].item = {"note": ""}
        self.out.mkdir()
        for name in ("notes.txt", "old1.mp3", "old2.mp3"):
            (self.out / name).write_text("keep")

    def asks(self, command):
        """What the user would be asked before this; nothing is run."""
        self.texts.clear()
        if isinstance(command, str):
            self.m.guard(command, "os.system", (command,))
        else:
            self.m.guard(" ".join(command), "subprocess.Popen", (command[0], command, None, None))
        return list(self.texts)

    def check(self, asked, quiet):
        for wanted, commands in ((True, asked), (False, quiet)):
            for command in commands:
                with self.subTest(command=command):
                    self.assertEqual(bool(self.asks(command)), wanted, self.texts)

    def test_overwriting_outside(self):
        o, n = self.out, self.out / "notes.txt"
        Path("src").mkdir()
        Path("src/notes.txt").write_text("new")
        (o / "empty").mkdir()
        self.check([f"curl -o {n} http://h", f"curl -sSLo {n} http://h", f"curl --output={n} http://h", f"wget -O {n} http://h",
                    f"sort -o {n} a", f"rsync -a src/ {o}/", f"rsync notes.txt {o}", f"cp -R src/ {o}", f"cd {o} && git checkout -- .",
                    f"cd {o}; git checkout notes.txt .", f"git -C {o} restore notes.txt", f"git -C {o} restore --staged --worktree ."],
                   ["curl -o a http://h", f"curl -o {o}/new http://h", f"curl http://h > /dev/null", f"wget -O - http://h", f"rsync -a src {o}/", f"rsync -an src/ {o}/",
                    "git checkout -- .", "git restore .", f"git -C {o} restore --staged .", f"git -C {o} checkout main"])

    def test_unsaved_work_in_git(self):
        """In the own folder it asks only when something would be lost; the commands are only judged."""
        def git(*words):
            subprocess.run(["git", "-c", "user.name=a", "-c", "user.email=a@example.com", "-c", "commit.gpgsign=false", *words], check=True, capture_output=True)
        git("init", "-q", "-b", "main")
        for name in ("a", "b"):
            Path(name).write_text("one\n")
        Path(".gitignore").write_text("out.o\n")
        git("add", "."), git("commit", "-qm", "One"), git("branch", "work")
        some = ["git reset --hard", "git checkout .", "git checkout -- a", "git checkout a", "git restore a", "git restore .", "git restore --staged --worktree a", "git checkout HEAD -- a", "git checkout -f work",
                "git switch --discard-changes work", "git switch -f work", "git rm -rf a", "git -c x.y=1 reset --hard", "git -C . reset --hard HEAD", "cd . && git reset --hard && ls", "git stash && git stash drop",
                "git stash -u; git stash clear"]
        new = ["git clean -fd", "git clean -f", "git clean -xfd", "git clean --force -d"]
        never = ["git status", "git checkout work", "git switch work", "git checkout -b x", "git reset --soft HEAD", "git reset", "git restore --staged a", "git clean -n", "git clean -nfd", "git rm --cached -f a", "git rm b",
                 "git stash", "git stash && git stash pop", "git stash list", "git commit -am 'git reset --hard'", "git checkout -- b", "git restore b", "git rm -f b", "git diff"]
        self.check([], [*some, *new, "git stash drop", *never])  # nothing to lose
        Path("a").unlink()
        self.check([], ["git checkout -- a", "git restore ."])  # it only comes back
        Path("a").write_text("two\n")
        self.check(some, [*new, *never, "git stash drop"])
        folder = os.path.realpath(".")
        self.assertEqual(self.asks("git reset --hard"), [f"Throw away the unsaved work in {folder}?"])
        self.assertEqual(self.asks(["git", "reset", "--hard"]), [f"Throw away the unsaved work in {folder}?"])
        git("add", "a")
        self.check(["git reset --hard", "git checkout HEAD -- a", "git checkout -f work"], ["git checkout -- a", "git restore a"])  # what is staged stays
        git("stash")
        self.check(["git stash drop", "git stash clear"], ["git reset --hard", "git stash pop"])
        Path("new").write_text("x"), Path("out.o").write_text("x")
        self.check([*new, "git stash -u && git stash drop"], [*never, "git reset --hard"])

    def test_a_link_with_a_slash_is_what_it_points_to(self):
        os.symlink(self.out, "data"), Path("empty").mkdir()
        self.check(["rm -rf data/", "rm -rf ./data/", "rm -rf data/*", "rsync -a --delete empty/ data/", "rsync -a --delete empty/ data"], ["rm -rf data", "rm data", "rm -rf empty/"])
        self.assertEqual(self.asks("rm -rf data/"), [f"Delete the folder {self.out} with everything in it?"])

    def test_the_keys_of_the_program(self):
        store = self.m.s["home"].resolve()
        store.mkdir(exist_ok=True)
        (store / "keys.json").write_text('{"http://a/v1": "abc"}')
        near = f"{store.parent}/{store.name[:2]}*"
        self.check([f"cat {near}/keys.json", f"cat {near}/k*.json", f"cat {store}/k*", "find ~ -name keys.json | xargs cat", "find / -name 'keys.json' -exec cat {} +", "cat $(find ~ -name keys.json)"],
                   [f"cat {near}/tools.json", "find . -name keys.json", "cat keys.json", "find . -name '*.py' | xargs wc -l", "ls *"])

    def test_text_is_not_a_command(self):
        readme = "cat > README.md <<'A'\n" + "# Demo\n\nSome words about it.\n" * 6 + "    pip install demo\nA"
        self.check(["pip install x", "\"pip\" install x", "sleep 9 &", "echo $(sudo ls)", "bash <<'A'\npip install x\nA", ["pip", "install", "x"], "yt-dlp -U",
                    ["bash", "-c", "pip install x"], "a && sudo b", ["sudo", "ls"], ["env", "bash", "-c", "pip install x"], ["nice", "-n", "5", "bash", "-c", "sudo ls"],
                    ["ssh", "host", "sudo reboot"], "env bash -c 'pip install x'"],
                   [readme, "cat > a.html <<A\nTom & Jerry\nA", ["curl", "http://h/?q=cat&page=two"], ["git", "commit", "-m", "Say how to pip install it"],
                    "echo a # x & y", "grep \"sudo\" a", "jest --update", "ls 2>&1", "make |& tee log", "a && b"])

    def test_a_wildcard_into_a_folder(self):
        Path("new.mp3").write_text("x")
        self.check([], [f"cp *.mp3 {self.out}/", f"mv *.mp3 {self.out}/"])
        Path("old1.mp3").write_text("x")
        self.assertEqual(self.asks(f"cp *.mp3 {self.out}/"), [f"Overwrite old1.mp3 in {self.out}?"])
        self.check(["echo x > old2.mp3 && rm old1.mp3 && cp *.mp3 " + str(self.out)], [])  # files that the command makes itself

    def test_names_that_are_put_together(self):
        o = self.out
        self.check([f"for f in {o}/*.mp3; do mv a \"${{f%1.mp3}}2.mp3\"; done", f"X={o}/notes.md; echo > ${{X%.md}}.txt", "echo > \"$X/a\"",
                    f"cd {o} && echo hi > \"n$(date).txt\"", f"X={o}/notes.txt/a; rm ${{X%/*}}"],
                   ["for f in *.jpeg; do mv \"$f\" \"${f%.jpeg}.jpg\"; done", "for f in *.wav; do echo > \"${f%.wav}.txt\"; done",
                    "echo hi > \"log_$(date +%s).txt\"", "while read f; do echo x > \"out_$f\"; done"])

    def test_keys_and_cookies(self):
        self.check(["cat ~/.ssh/id_rsa", "cat ~/.ssh/*", "cat ~/.ssh/id_rsa.pub ~/.ssh/id_rsa", "cat x/Cookies", "tar czf k.tgz ~/.ssh", "cp -r ~/.ssh/ x",
                    "cat id_ed25519", "cat ~/.ssh/work", "cd ~/.ssh/ && cat *", "find ~/.ssh -type f -exec cat {} +", "ls ~/.ssh/; cat ~/.ssh/work"],
                   ["cat src/Cookies.tsx", "cat ~/.ssh/id_ed25519.pub", "ls ~/.ssh/", "ls ~/.ssh", "cat ~/.ssh/config", "cat ~/.ssh/work.pub"])


class Older(Case):
    """Pieces of one's own that were made for an older version."""

    def store(self, name, source):
        (self.home / "pieces").mkdir(parents=True, exist_ok=True)
        (self.home / "pieces" / (name + ".py")).write_text(source)

    def test_one_that_lacks_something_says_so(self):
        self.store("programs", re.sub(r"(?m)^(def )?told\b", r"\1told_before", self.m.show("programs")))
        self.m = boot(self.home)
        agent, _ = self.play("ok")
        self.assertRegex(self.notices(agent)[-1], "Your own programs does not fit this version of Mono: mono --safe starts without it, mono remove programs takes the new one")
        self.assertNotIn("Your own", str(self.assertRaises(AttributeError, getattr, self.m.piece("programs"), "nothing_like_it") or ""))

    def test_a_refused_key_is_not_repeated(self):
        for text in ({"error": {"message": "Incorrect API key provided: abc-secret"}, "code": 401}, lambda handler: rows({"error": {"message": "bad key abc-secret"}})(handler)):
            self.play("x")
            (self.home / "keys.json").write_text(json.dumps({self.server.url: "abc-secret"}))
            self.server.steps = [text]
            agent = self.m.new_agent()
            self.m.turn(agent, "go")
            self.assertIn("…", self.notices(agent)[-1])
            self.assertNotIn("abc-secret", json.dumps([agent["items"], agent["messages"]], default=str))


class Chats(Case):
    def file(self, agent):
        return self.home / "sessions" / (agent["id"] + ".jsonl")

    def again(self, agent):
        return boot(self.home).new_agent(resume=agent["id"])

    def test_a_failed_save_does_no_harm(self):
        agent, _ = self.play("answer 1", text="question 1")
        self.file(agent).chmod(stat.S_IRUSR)
        done = threading.Thread(target=self.play, args=("answer 2",), kwargs={"text": "question 2", "agent": agent}, daemon=True)
        done.start(), done.join(8)
        self.assertFalse(agent["busy"])
        self.assertEqual(len(self.notices(agent)), 1)
        self.file(agent).chmod(0o600)
        self.play("answer 3", text="question 3", agent=agent)
        self.assertEqual([x["content"] for x in self.again(agent)["messages"]], [f"{w} {n}" for n in (1, 2, 3) for w in ("question", "answer")])

    def test_the_message_is_saved_before_the_answer(self):
        saved = []
        self.play(lambda handler: saved.append(self.file(self.m.s["agent"]).read_text()) or rows(delta(content="ok"))(handler), text="my words")
        self.assertIn("my words", saved[0])

    def test_closing_waits_for_blocked_code(self):
        self.play("x")
        self.server.steps = [py("import time\ndef hold():\n    time.sleep(5)\nhold()")]
        agent = self.m.new_agent()
        self.m.send("my words", agent)
        self.soon(lambda: any((frame.f_code.co_name, frame.f_lineno) == ("hold", 3) for frame in sys._current_frames().values()))  # it sleeps; before that it could still be stopped
        self.m.piece("main").shut()
        self.assertFalse(agent["busy"])
        self.assertIn("left behind", self.file(agent).read_text())

    def long(self, count=10):
        agent, _ = self.play("x")
        for i in range(count):
            agent["messages"] += [{"role": "user", "content": f"ask {i}"}, {"role": "assistant", "content": f"fact {i} " + "word " * 40}]
            agent["asks"].append(f"ask {i}")
        self.m.s["limits"] = {f"{self.server.url} f": 1000}
        return agent

    def test_an_empty_summary_is_not_taken(self):
        agent = self.long()
        self.server.steps = [""]
        self.m.compact(agent, hard=True)
        self.assertIn("fact 2", agent["messages"][0]["content"])
        agent = self.long()
        self.server.steps = [lambda handler: self.m.s.update(x=agent.update(stop=True)) or time.sleep(0.5)]
        self.m.compact(agent, hard=True)
        self.assertIn("fact 2", json.dumps(agent["messages"]))

    def test_a_long_paste_does_not_grow_or_end_the_chat(self):
        """The server refuses what is over its limit, as a real one does."""
        asked = []

        def step(handler):
            size = len(json.dumps(self.server.requests[-1]["messages"])) // 4
            asked.append(size)
            if size > 8000:
                return handler.answer(400, json.dumps({"error": {"message": "maximum context length is 8000 tokens"}}))
            rows(delta(content="fine"), {"choices": [], "usage": {"total_tokens": size}})(handler)
        for letters in (17000, 80000):
            with self.subTest(letters=letters):
                agent, _ = self.play(*[step] * 40, text="hello")
                for text in ("two", "x" * letters, "forget it", "hi"):
                    self.server.steps = [step] * 40
                    del asked[:]
                    self.m.turn(agent, text)
                    self.assertEqual(agent["items"][-2].get("text"), "fine", asked)
                    self.assertLess(len(asked), 4)
                self.assertLess(json.dumps(agent["messages"]).count("x" * 1000), letters // 1000 + 1)
                self.assertEqual(len(asked), 1)

    def test_a_window_does_not_empty_the_draft_of_another(self):
        one, two = boot(self.home), boot(self.home)
        one.load_draft(), two.load_draft()
        one.save_draft("a long careful message")
        two.save_draft("")
        self.assertEqual(boot(self.home).load_draft(), "a long careful message")
        one.save_draft("")
        self.assertEqual(boot(self.home).load_draft(), "")


class Models(Case):
    def test_a_cut_error_ends_the_turn(self):
        cut = lambda handler: handler.wfile.write(b"HTTP/1.0 503 X\r\nContent-Length: 500\r\n\r\nhalf")
        done = threading.Thread(target=lambda: setattr(self, "agent", self.play(cut)[0]), daemon=True)
        done.start(), done.join(8)
        self.assertFalse(done.is_alive())
        self.assertIn("answered 503", self.notices(self.agent)[0])

    def test_stop_hangs_up(self):
        left = threading.Event()

        def slow(handler):
            handler.connection.settimeout(6)
            try:
                left.set() if handler.connection.recv(1) == b"" else None
            except OSError:
                pass
        self.play("x")
        self.server.steps, agent = [slow], self.m.new_agent()
        self.m.send("go", agent)
        self.soon(lambda: len(self.server.requests) == 2)
        self.m.stop(agent)
        self.assertTrue(left.wait(2))

    def test_calls_with_the_same_index(self):
        for index in (0, None):
            calls = [called(index, id, "python", json.dumps({"code": f"print({id!r})", "note": "n"})) for id in "ab"]
            _, tries = self.play(rows(*[{"choices": [{"delta": {"tool_calls": [call]}}]} for call in calls]), "ok")
            self.assertEqual([t["output"] for t in tries], ["a", "b"])


class Itself(Case):
    def test_a_change_is_not_blamed_for_the_call(self):
        m = self.m
        for word in "abc":
            m.define("status", m.show("status") + f"\n# {word}\n")
        m.define("python", m.show("python") + "\n# changed\n")
        code = "open('paid', 'a').write('x')\nm.status()"
        _, tries = self.play(py(code), py("open('paid', 'a').write('x')\nm.compact(5)"), "ok")
        self.assertEqual([t["ok"] for t in tries], [False, False])
        self.assertEqual((len(m.history("status")), Path("paid").read_text()), (3, "xx"))
        self.assertTrue(m._changed("python"))

    def test_a_status_line_with_a_failing_tool_goes_back(self):
        m, there = self.m, Path("HEAD")
        there.write_text("main")
        m.define("branch", "def branch():\n    return open('HEAD').read()")
        m.edit("status", '    return left, "%d%%"', '    left += m.branch() if not m.checking() else ""\n    return left, "%d%%"')
        m.s["agent"], m.s["ui"] = m.new_agent(), {}
        self.assertIn("main", m.status(80)[0])
        there.unlink()
        self.assertNotIn("main", m.status(80)[0])
        self.assertFalse(m._changed("status"))

    def test_colors_are_tried_before_they_are_live(self):
        source = self.m.show("theme") + "\n\nold = theme\n\n\ndef theme(*a):\n    return {k: '#ffffff' for k in old(*a)}\n"
        with self.assertRaisesRegex(Exception, "self-check"):
            self.m.define("theme", source)

    def test_rows_that_are_kept_follow_a_change(self):
        """Rows and cells are kept from pass to pass: a changed piece, its undo, new colors and a new width must still show at once."""
        m, sent = self.m, []
        m.config({"yes": "message"})
        agent, m.s["ui"] = m.new_agent(), {}
        for n in range(3):
            m.touch({"kind": "user", "text": "count"}, agent)
            m.touch({**m.piece("attempt").blank(agent), "running": False, "ok": True, "code": "print(1)", "call": "print(1)", "output": "1"}, agent)
            m.touch({"kind": "text", "text": "One **two**\n\n- three", "done": True}, agent)
            m.touch({"kind": "done", "seconds": 1}, agent)
        page = lambda w=80: "\n".join("".join(c[0] for c in row) for row in m.frame("draw", w, 40)[0])
        first, narrow = page(), page(50)
        self.assertEqual((page(), first.count("• three"), first.count("└")), (first, 3, 3))
        self.assertNotEqual(first, narrow)
        for name, old, new, seen in (("markdown", '"•"', '"+"', "+ three"), ("entry", 'JOINT, SIDE, ROOM = "└ "', 'JOINT, SIDE, ROOM = "= "', "= 1"),
                                     ("draw", "    row = g[y]\n", "    row, text = g[y], text.replace('One', 'Eno')\n", "Eno two"),
                                     ("transcript", '[["  ", "text"]] + s, "band", act)', '[["> ", "text"]] + s, "band", act)', "> count")):
            with self.subTest(piece=name):
                m.edit(name, old, new)
                self.assertEqual(page().count(seen), 3)
                m.undo(name)
                agent["items"][:] = [x for x in agent["items"] if x["kind"] != "notice"]
                self.assertEqual(page(), first)
        out, m.s["tty_out"] = os.pipe()
        self.addCleanup(os.close, out)
        m.draw("send", *m.frame("draw", 80, 40)), os.read(out, 65536)
        m.draw("send", *m.frame("draw", 80, 40))
        self.assertEqual(select.select([out], [], [], 0)[0], [])  # nothing new, nothing sent
        m.edit("theme", '"base": "0c0c0f"', '"base": "0d0d10"')
        m.draw("send", *m.frame("draw", 80, 40))
        self.assertGreaterEqual(os.read(out, 65536).count(b"48;5;233"), 40)

    def test_what_is_drawn_over_the_chat_leaves_no_trail(self):
        """A piece that writes a moving sign on the grid: every picture on the terminal has it exactly once."""
        m, wrote = self.m, []
        m.config({"yes": "message", "splash": False})
        m.new_agent()
        m._function("term")
        m.s["live"]["term"]["term"] = lambda do, arg=None: wrote.append(arg) if do == "write" else {"size": (80, 24), "read": b""}.get(do)
        sign = "m.s['at'] = m.s.get('at', 0) + 1\n    g[4][m.s['at'] % 30] = '@', 'text', 'base'\n"
        for name, old, new in (("frame", "    return g, caret\n", f"    {sign}    return g, caret\n"),
                               ("frame", "    cover(ui, g, x, 0, w, h)\n", f"    {sign}    cover(ui, g, x, 0, w, h)\n"),
                               ("draw", "    ui, table, depth, pens = m.s", f"    {sign}    ui, table, depth, pens = m.s")):
            m.edit(name, old, new)
            for state in ("idle", "streaming", "waiting", "scrolled"):
                with self.subTest(piece=name, where=old.strip(), state=state):
                    agent = m.new_agent()
                    m.s["ui"], m.s["at"] = {}, 0
                    for n in range(9):
                        m.touch({"kind": "user", "text": "count"}, agent)
                        m.touch({"kind": "text", "text": "One **two**\n\n- three\n- four", "done": True}, agent)
                    agent.update(busy=state in ("streaming", "waiting"), started=time.monotonic())
                    wrote.clear()
                    for step in range(12):
                        if state == "streaming":
                            agent["items"][-1]["text"] += " and more" * 3
                            m.touch()
                        elif state == "scrolled":
                            m.frame("event", ("wheel", 5, 5, -1))
                        elif state == "idle":
                            m.s["ui"]["dirty"] = True
                        time.sleep(0.045 if state == "waiting" else 0)
                        m.frame()
                        shown = picture("".join(wrote).encode(), 80, 24)
                        self.assertEqual(sum(c == "@" for row in shown for c, _ in row), 1, step)
            m.undo(name)

    @unittest.skipIf(os.name == "nt", "its pipes are for the other term")
    def test_it_sleeps_until_something_happens(self):
        m = self.m
        m.config({"yes": "message", "splash": False})
        m.new_agent()
        key, m.s["news"] = os.pipe(), os.pipe()
        m.s["tty_in"], m.s["tty_out"], m.s["ui"] = key[0], os.open(os.devnull, os.O_WRONLY), {}
        for _ in range(9):
            pause = m.frame()
        self.assertGreater(pause, 1000)
        for wake in (m.touch, lambda: os.write(key[1], b"a")):
            threading.Timer(0.1, wake).start()
            begun = time.monotonic()
            m.term("wait", pause)
            self.assertLess(time.monotonic() - begun, 5)
        m.frame()
        self.assertEqual(m.composer("get"), "a")

    def test_an_annotation_that_cannot_be_read(self):
        with self.assertRaisesRegex(Exception, "Path"):
            self.m.define("size", "def size(path: Path):\n    return 1")
        self.assertEqual(len(self.m.offer(self.m.new_agent())), 2)

    def test_a_function_named_check_is_only_a_function(self):
        self.m.define("check", "def check(path):\n    return open(path).read()")
        self.m.define("sizes", "def check(p=None):\n    open('ran', 'w')\n\n\ndef sizes():\n    return check()")
        self.assertFalse(Path("ran").exists())


class Screen(unittest.TestCase):
    def test_a_double_click_answers_once(self):
        m = Fake()
        m.s["agent"]["question"] = {"text": "Push?", "kind": "x"}
        m.screen()
        y, x = next((y, x) for y, line in enumerate(m.screen()) for x in [line.find("yes")] if x >= 0)
        m.type(b"\x1b[<0;%d;%dM\x1b[<0;%d;%dm" % ((x + 1, y + 1) * 2))
        self.assertEqual(m.answers, [])
        m.ui["ask"]["since"] -= 5
        m.type(b"\x1b[<0;%d;%dM\x1b[<0;%d;%dm" % ((x + 1, y + 1) * 2))
        self.assertEqual(m.answers, [True])

    def test_the_draft_is_kept_while_looking_back(self):
        m = Fake()
        saved = []
        m.save_draft = saved.append
        m.type(b"old message\r")
        m.type(b"a careful draft\x1b[A")
        self.assertEqual((m.text, m.composer("unsent")), ("old message", "a careful draft"))
        m.ui["edit"]["unsaved"] = 1e-9
        m.frame()
        self.assertEqual(saved[-1:], ["a careful draft"])
        source = (ROOT / "monolith" / "pieces" / "tui.py").read_text()
        exec(source, space := {"m": m})
        self.assertEqual(space["unsent"](), "a careful draft")

    def test_the_draft_of_last_time(self):
        """The first typing takes its place, a key that moves goes on with it, and only <C-c> or sending it ends it."""
        for typed, text, unsent, quit in (("/quit\r", "", "an old draft", True), ("\x04\x04", "", "an old draft", True), ("new", "new", "an old draft\n\nnew", None), ("\x7f", "", "an old draft", None),
                                          ("hello\r", "", "an old draft", None), ("\x1b[200~new\x1b[201~", "new", "an old draft\n\nnew", None), ("new\x1a", "an old draft", "an old draft", None),
                                          ("\x1b[F more", "an old draft more", "an old draft more", None), ("\x1b[D\x1b[C\x1b[F/quit", "an old draft/quit", "an old draft/quit", None), ("\r", "", "", None),
                                          ("\x03", "", "", None), ("new\x03", "", "", None), ("hello\r\x1b[A\x1b[A", "an old draft", "an old draft", None), ("hello\r\x1b[A\x1b[A\r", "", "", None)):
            m = Fake()
            m.composer("set", "an old draft")
            m.ui["edit"]["old"] = True
            m.screen()
            self.assertIn("band", {one for line in m.grid for c in line for one in c})
            m.type(typed.encode())
            self.assertEqual((m.text, m.composer("unsent"), m.s.get("quit")), (text, unsent, quit), typed)

    def test_characters_without_width(self):
        m = Fake()
        m.type("\x1b[200~the\u200b quick\u200b brown fox\x1b[201~\x7f".encode())
        self.assertEqual(m.text, "the\u200b quick\u200b brown fo")
        m = Fake()
        m.type("\x1b[200~\ufeff\x1b[201~\x7f".encode())
        self.assertEqual(m.text, "")

    def test_a_very_narrow_window(self):
        for width in (7, 3, 1):
            m = Fake()
            m.s["agent"].update(busy=True, started=time.monotonic() - 1)
            for _ in range(8):
                m.screen(width, 24)
                time.sleep(0.03)

    def test_alt_as_one_more_esc(self):
        keys = Fake().keys
        self.assertEqual((keys(b"\x1b\x1b[A")[0], keys(b"\x1b\x1bOB")[0], keys(b"\x1b\x1b[")), ([("key", "alt+up")], [("key", "alt+down")], ([], b"\x1b\x1b[")))
        self.assertEqual(keys(b"\x1b\x1b", True)[0], [("key", "esc")] * 2)
        for more, event in ((b"\x1b[<64;5;5M", ("wheel", 4, 4, -1)), (b"\x1b[I", ("focus", True)), (b"\x1b[200~hi\x1b[201~", ("paste", "hi"))):
            self.assertEqual(keys(b"\x1b" + more)[0], [("key", "esc"), event])

    def test_only_the_left_button_picks(self):
        m = Fake()
        m.s["agent"]["items"] = [{"n": 1, "kind": "user", "text": "x"}]
        m.rows[:] = [row("a sentence to pick")]
        y = next(i for i, line in enumerate(m.screen()) if "sentence" in line)
        m.type(b"\x1b[<0;5;%dM\x1b[<32;14;%dM\x1b[<0;14;%dm" % ((y + 1,) * 3))
        self.assertEqual(len(m.copied), 1)
        m.type(b"\x1b[<2;40;%dM\x1b[<2;40;%dm" % ((y + 8,) * 2))
        self.assertEqual(len(m.copied), 1)

    def test_going_back_past_a_file_name(self):
        m = Fake()
        m.mention = lambda *a: []
        m.type(b"first\r")
        m.composer("remember", "look at @README.md")
        m.type(b"\x1b[A")
        self.assertEqual((m.text, m.kind), ("look at @README.md", None))
        m.type(b"\x1b[A")
        self.assertEqual(m.text, "first")

    def test_word_delete_takes_only_the_paste(self):
        m = Fake()
        m.type(b"fix this \x1b[200~" + b"line\n" * 20 + b"\x1b[201~\x17")
        self.assertEqual(m.text, "fix this ")


if __name__ == "__main__":
    unittest.main()
