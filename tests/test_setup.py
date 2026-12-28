"""setup, as the least patient user would run it: a new home folder, local fakes as services, a pseudo terminal."""
import fcntl, http.server, json, os, pty, re, select, shutil, signal, struct, subprocess, sys, tempfile, termios, threading, time, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
from test_core import boot
from test_format import Messages

ROUTER, XAI, PLAIN = "sk-or-v1-good-key-123", "xai-good-key-456", "good-key-789"
MARK = "# added by monolith setup"
# Runs the real file with other addresses: nothing of this computer and no real service is asked.
START = """
import importlib.machinery, importlib.util, json, sys
sys.dont_write_bytecode = True
loader = importlib.machinery.SourceFileLoader("setup", sys.argv[1])
s = importlib.util.module_from_spec(importlib.util.spec_from_loader("setup", loader))
loader.exec_module(s)
urls, local = json.loads(sys.argv[2])
for row in s.SERVICES:
    if row.get("url"):
        row["url"] = urls.get(row["name"], "http://127.0.0.1:9/v1")
s.LOCAL = [tuple(row) for row in local]
s.ANTHROPIC = urls.get("anthropic", s.ANTHROPIC)
if "nogit" in urls:
    s.has_git = lambda: False
sys.argv = ["setup", *sys.argv[3:]]
sys.exit(s.main())
"""
REFUSED = {  # key: what a service says to it
    "broke": (429, "You exceeded your current quota, please check your plan and billing details."),
    "busy": (429, "Rate limit reached."),
    "old": (400, "The API key has expired.")}


signal.signal(signal.SIGINT, signal.default_int_handler)  # a shell lets what it starts in the background ignore ctrl+c


class Service:
    """A fake service. models: their ids; one with "notool" in it never calls, one with "effort" wants reasoning_effort none.
    keys None: it needs none. listing: "open" for everybody, "denied" for all."""

    def __init__(self, *models, keys=(ROUTER, XAI, PLAIN), listing="", ollama=None):
        self.asked, self.models, fake = [], models, self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def out(self, code, data):
                body = json.dumps(data).encode()
                self.send_response(code)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def refused(self):
                key = (self.headers.get("Authorization") or "").removeprefix("Bearer ")
                if keys is None or key in keys:
                    return False
                code, text = REFUSED.get(key, (401, f"Incorrect API key provided: {key}"))
                self.out(code, {"error": {"message": text}})
                return True

            def do_GET(self):
                fake.asked.append(("GET", self.path))
                if self.path == "/v1/models" and listing == "denied":
                    self.out(403, {"code": "permission-denied", "error": "This key may not do that."})
                elif self.path == "/v1/models" and (listing == "open" or not self.refused()):
                    self.out(200, {"data": [{"id": name, "created": 100 - n} for n, name in enumerate(fake.models)]})
                elif self.path == "/api/ps" and ollama:
                    self.out(200, {"models": [{"name": name, "context_length": ollama} for name in fake.models]})
                elif self.path != "/v1/models":
                    self.out(404, {"error": "no such page"})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                fake.asked.append(("POST", self.path))
                if self.path == "/api/show":
                    return self.out(200, {"capabilities": ["completion"] + ["tools"] * ("plain" not in body["model"])})
                if self.refused():
                    return
                if "effort" in body["model"] and body.get("reasoning_effort") != "none":
                    return self.out(400, {"error": {"message": "Function tools with reasoning_effort are not supported in chat completions."}})
                call = {"index": 0, "id": "c1", "function": {"name": "ready", "arguments": "{}"}}
                calls = "notool" not in body["model"] and '"ready"' in json.dumps(body.get("tools")) and body["messages"][-1]["role"] != "tool"
                self.out(200, {"choices": [{"message": {"tool_calls": [call]} if calls else {"content": "ok"}, "finish_reason": "stop"}]})
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.port = self.server.server_port
        self.url = f"http://127.0.0.1:{self.port}/v1"

    def close(self):
        self.server.shutdown(), self.server.server_close()


class Screen:
    """What a terminal shows of the bytes, as far as setup uses it: rows of (character, style)."""

    def __init__(self, wide):
        self.wide, self.rows, self.x, self.y, self.style, self.caret = wide, [[]], 0, 0, "", True

    def resize(self, wide):
        """As most terminals do it: a row that is too long now goes on in the next one, and the caret stays with its text."""
        out = []
        for n, row in enumerate(self.rows):
            parts = [row[i:i + wide] for i in range(0, max(1, len(row)), wide)]
            if n == self.y:
                self.y, self.x = len(out) + min(self.x // wide, len(parts) - 1), min(self.x, len(parts[-1]))
            out += parts
        self.rows, self.wide = out, wide

    def feed(self, text):
        for part in re.findall(r"\x1b\[\??[\d;]*[A-Za-z]|.", text, re.S):
            if part[0] == "\x1b" and len(part) > 1:
                number, kind = re.sub(r"\D", "", part), part[-1]
                if kind == "m":
                    self.style = "" if number in ("", "0") else number
                elif kind == "A":
                    self.y = max(0, self.y - int(number or 1))
                elif kind == "K":
                    del self.rows[self.y][self.x:]
                elif kind == "J":
                    del self.rows[self.y + 1:], self.rows[self.y][self.x:]
                elif number == "25":
                    self.caret = kind == "h"
                else:
                    raise AssertionError(f"setup sent {part!r}")
            elif part == "\r":
                self.x = 0
            elif part == "\n":
                self.down()
            else:
                if self.x >= self.wide:
                    self.x = 0
                    self.down()
                row = self.rows[self.y]
                row += [(" ", "")] * (self.x + 1 - len(row))
                row[self.x] = part, self.style
                self.x += 1

    def down(self):
        self.y += 1
        if self.y == len(self.rows):
            self.rows.append([])

    def text(self):
        return "\n".join("".join(c for c, _ in row).rstrip() for row in self.rows).strip("\n")


class Terminal:
    """setup in a pseudo terminal."""

    def __init__(self, test, words, env, wide=80, high=24):
        self.master, self.slave = pty.openpty()
        fcntl.ioctl(self.slave, termios.TIOCSWINSZ, struct.pack("HHHH", high, wide, 0, 0))
        self.before, self.seen, self.sizes = termios.tcgetattr(self.slave), b"", [(0, wide)]
        report, mine = os.pipe()  # a shell owns the terminal and outlives setup, so that the terminal can be looked at afterwards
        script = """trap : INT; /bin/bash -c 'echo $$ >&%d; exec "$@"' x "$@"; echo $? >&%d; exec sleep 99""" % (mine, mine)
        self.process = subprocess.Popen(["/bin/bash", "-c", script, "x", *words], stdin=self.slave, stdout=self.slave, stderr=self.slave, env=env,
                                        start_new_session=True, pass_fds=[mine], preexec_fn=lambda: fcntl.ioctl(0, termios.TIOCSCTTY, 0))
        os.close(mine)
        self.test, self.report = test, os.fdopen(report)
        self.pid = int(self.report.readline())
        test.addCleanup(self.close)

    def close(self):
        for stop in (lambda: os.kill(self.pid, signal.SIGKILL), self.process.kill):
            try:
                stop()
            except OSError:
                pass
        self.process.wait(), self.report.close()
        os.close(self.master), os.close(self.slave)

    def read(self, seconds=0.0):
        while select.select([self.master], [], [], seconds)[0]:
            self.seen += os.read(self.master, 65536)

    @property
    def screen(self):
        screen = Screen(self.sizes[0][1])
        for (start, wide), (end, _) in zip(self.sizes, [*self.sizes[1:], (len(self.seen), 0)]):
            screen.resize(wide)
            screen.feed(self.seen[start:end].decode("utf-8", "ignore"))
        return screen

    def resize(self, wide):
        self.read(0.1)
        self.sizes.append((len(self.seen), wide))
        fcntl.ioctl(self.slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, wide, 0, 0))
        return self

    def until(self, text, seconds=20):
        end = time.monotonic() + seconds
        while not any(one in self.screen.text() for one in text.split("|")):
            self.test.assertLess(time.monotonic(), end, f"never seen: {text}\n{self.screen.text()}")
            self.read(0.02)
        return self

    def type(self, text):
        os.write(self.master, text.encode())
        return self

    def ended(self, code=0):
        """The end: the terminal is as it was and the caret is back. Returns what the screen shows."""
        end = time.monotonic() + 40
        while not select.select([self.report], [], [], 0)[0]:
            self.test.assertLess(time.monotonic(), end, self.screen.text())
            self.read(0.02)
        self.read(0.05)
        screen, after = self.screen, termios.tcgetattr(self.slave)
        after[3] &= ~termios.PENDIN
        self.test.assertEqual(int(self.report.readline()), code, screen.text())
        self.test.assertEqual(after, self.before)
        self.test.assertTrue(screen.caret)
        self.test.assertNotIn("Traceback", screen.text())
        return screen.text()


class Setup(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name).resolve() / "a home"
        self.home.mkdir()
        self.store = self.home / ".monolith"
        self.env = {"HOME": str(self.home), "PATH": "/usr/bin:/bin", "SHELL": "/bin/zsh", "TERM": "xterm-256color", "LANG": "en_US.UTF-8"}
        self.urls, self.local = {}, []

    def service(self, *models, name="xai", **more):
        service = Service(*models, **more)
        self.addCleanup(service.close)
        self.urls[name] = service.url
        return service

    def here(self, name, text, *models, **more):
        service = Service(*models, keys=None, **more)
        self.addCleanup(service.close)
        self.local.append((name, text, service.port))
        return service

    def words(self, *words):
        return [sys.executable, "-c", START, str(ROOT / "setup"), json.dumps([self.urls, self.local]), *words]

    def run_it(self, *words, text="", code=0, env=None):
        """Without a terminal; returns (all lines, the last one as data)."""
        done = subprocess.run(self.words(*words), input=text, capture_output=True, text=True, env={**self.env, **(env or {})})
        self.assertEqual(done.returncode, code, done.stdout + done.stderr)
        self.assertEqual(done.stderr, "")
        return done.stdout, json.loads(done.stdout.splitlines()[-1])

    def remove(self):
        return subprocess.run(self.words("--remove"), check=True, capture_output=True, text=True, env=self.env).stdout

    def terminal(self, *words, wide=80, high=24, **env):
        return Terminal(self, self.words(*words), {**self.env, **env}, wide, high)

    def first(self, **more):
        return self.terminal(**more).until("Esc leaves")

    def config(self):
        return json.loads((self.store / "config.json").read_text())

    def keys(self):
        return json.loads((self.store / "keys.json").read_text())

    def files(self):
        return {str(path.relative_to(self.home)): path.read_text() for path in self.home.rglob("*") if path.is_file()}

    # ---- in a terminal ----

    def test_enter_and_a_key(self):
        """The shortest way, with a key that may only chat: Enter, paste, Enter, no."""
        service = self.service("grok-4.7", listing="denied")
        run = self.first(high=60)
        self.assertRegex(run.screen.text(), r"^welcome to the monolith wizard [\d.]+\n  ✓ python 3\.\d+\n  ✓ git\n  ✓ mono .*\n  ✓ folders\n  • path  added at the end\n\nChoose a model provider:\n  > openrouter\n    openai\n    anthropic\n")
        self.assertFalse(run.screen.caret)
        run.type("invite").until("> Beta key").type("\r").until("your invite").type(XAI + "\r").until("base patches? (Y/n)").type("\r").until("launch your monolith now? (Y/n)").type("n")
        said = run.ended()
        self.assertIn("Choose a model provider: Beta key\n  key: ••••••••\n  ✓ xai/grok-4.7\n\nDo you want to get base patches? yes\n\nsetup complete\n  path  one line added to ~/.zshrc\n┌───", said)
        self.assertTrue(said.endswith("Do you want to launch your monolith now? no\nmono  in a new window"), said)
        self.assertNotIn(XAI.encode(), run.seen)
        self.assertEqual(self.keys(), {service.url: XAI})
        self.assertEqual((self.store / "keys.json").stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.config(), {"model": "xai/grok-4.7", "models": {"xai/grok-4.7": {"base_url": service.url, "model": "grok-4.7", "context": 128000}}})
        self.assertNotIn(("GET", "/v1/models"), service.asked)
        self.assertTrue((self.store / "update").exists())
        shells = [["/bin/bash", "-c", ". ~/.zshrc; mono run 'say ok'"]] + [["/bin/zsh", "-ic", "mono run 'say ok'"]] * os.path.exists("/bin/zsh")
        for words in shells:  # a new window
            done = subprocess.run(words, capture_output=True, text=True, env=self.env, cwd=self.home, stdin=subprocess.DEVNULL,
                                  start_new_session=True, timeout=30)
            self.assertEqual(done.stdout.strip(), "ok", done.stderr)

    def test_another_mono_that_comes_first(self):
        """The end says what starts this one: in a new window the other one would come too."""
        self.service("grok-4.7")
        other = self.home / "older"
        other.mkdir()
        (other / "mono").write_text("#!/bin/sh\necho older\n"), (other / "mono").chmod(0o755)
        path = f"{other}:/usr/bin:/bin"
        said = self.end(self.terminal(PATH=path).until("another program has this name").until("Esc leaves").type("beta\r").until("your invite").type(XAI + "\r"))
        self.assertTrue(said.endswith("launch your monolith now? no\n~/.local/bin/mono  mono alone starts another program"), said)
        for words, want in (("mono", "older"), ("~/.local/bin/mono run 'say ok'", "ok")):
            done = subprocess.run(["/bin/bash", "-c", ". ~/.zshrc; " + words], capture_output=True, text=True, env={**self.env, "PATH": path}, cwd=self.home, stdin=subprocess.DEVNULL, timeout=30)
            self.assertEqual(done.stdout.strip(), want, done.stderr)

    def rows(self, run):
        """The list that is open: its rows, the chosen one first."""
        found = re.findall(r"^ +(>)? (\S.*?)(?:  .*)?$", run.screen.text().split("provider:")[-1], re.M)
        return [name for on, name in found if on] + [name for on, name in found if not on and not name.startswith(("Esc", "1/"))]

    def test_search(self):
        run = self.first()
        for word, first, most in (("op", "openrouter", 4), ("claude", "anthropic", 2), ("GPT", "openai", 2), ("grok", "xai", 2), ("glm", "z.ai", 2), ("qwen", "alibaba", 2),
                                  ("router", "openrouter", 2), ("ollama c", "ollama cloud", 2), ("beta", "Beta key", 2), ("invi", "Beta key", 2), ("gemini", "google", 2), ("kimi", "moonshot", 2), ("zzz", "custom", 1)):
            run.type(word).until("provider: " + word)
            rows = self.rows(run)
            self.assertEqual((rows[0], rows[-1], len(rows) <= most), (first, "custom", True), (word, rows))
            self.assertEqual(len(run.screen.text().split("provider:")[1].split("Esc")[0].splitlines()), 10)  # as high as before
            run.type("\x7f" * len(word))
            time.sleep(0.1)
        run.type("\x1b[A").until("> custom").type("\x1b[A").until("> Beta key").type("\x0e\x1bOB").until("> openrouter").type("\x0e").until("> openai").type("\x10").until("> openrouter")
        run.type("\x7f\x1b[C").type("\x1b")
        self.assertTrue(run.ended(1).endswith("Nothing was changed."))
        self.assertEqual(self.files(), {})

    def test_a_server_on_this_computer(self):
        """Its name puts custom first, and Enter then has its usual address."""
        run = self.first()
        for word, port in (("ollama", 11434), ("lm studio", 1234), ("LMStudio", 1234), ("llama.cpp", 8080), ("vllm", 8000), ("local", 11434)):
            run.type(word).until("provider: " + word)
            rows = self.rows(run)
            self.assertEqual((rows[0].split("  ")[0], "ollama cloud" in rows), ("custom", word == "ollama"), rows)
            run.type("\r").until(f"address: localhost:{port}").type("\x1b").until("Esc leaves").type("\x7f" * len(word))
            time.sleep(0.1)
        run.type("custom\r").until("Ollama is at localhost:11434")
        self.assertIn("address:\n", run.screen.text())
        run.type("127.0.0.1:9\r").until("key:").type("\r").until("Is it running?").type("\x03").ended(130)

    def test_an_empty_answer_says_something(self):
        run = self.first().type("openai\r").until("password for programs").type("\r").until("A key is needed. From platform.openai.com").type("\r\r").until("A key is needed.")
        run.type("\x03").ended(130)

    def test_back_and_forth(self):
        """Back to the list by Esc or by Backspace in an empty field; what was entered is there again."""
        run = self.first()
        run.type("opena").until("> openai").type("\r").until("platform.openai.com").type("secret").until("••••••").type("\x1b").until("Esc leaves")
        text = run.screen.text()
        self.assertIn("provider: opena", text)
        self.assertNotIn("key", text)
        run.type("\r").until("key: ••••••").type("\x7f" * 7).until("Esc leaves").type("\x1b")
        self.assertTrue(run.ended(1).endswith("added at the end\n\nNothing was changed."))

    def test_ctrl_c_everywhere(self):
        for typed, wait in (("", "Esc leaves"), ("beta\r", "your invite"), ("beta\rabc", "•••")):
            run = self.first().type(typed).until(wait).type("\x03")
            self.assertTrue(run.ended(130).endswith("Nothing was changed."))
        run = self.first()
        os.kill(run.pid, signal.SIGTERM)
        run.ended(143)
        self.assertEqual(self.files(), {})

    def slow(self, service, seconds):
        handler = service.server.RequestHandlerClass
        quick = handler.do_POST

        def late(request):
            time.sleep(seconds)
            quick(request)
        handler.do_POST = late

    def test_a_slow_model(self):
        """What is being done is seen while the question about patches is open, with the seconds; ctrl+c leaves nothing behind."""
        self.slow(self.service("grok-4.7"), 1.6)
        temp = Path(self.home, "temp")
        temp.mkdir()
        for no_color in ("", "1"):
            run = self.terminal(TMPDIR=str(temp), NO_COLOR=no_color).until("Esc leaves").type("beta\r").until("your invite").type(XAI + "\r").until("(Y/n)", 1.5)
            self.assertRegex(run.screen.text(), r"\n  \S xai/grok-4\.7\n\nDo you want")
            self.assertEqual(len(list(temp.iterdir())), 1)
            if no_color:
                run.type("\x03").ended(130)
                self.assertNotRegex(run.seen.decode(), r"\x1b\[\d*m")
                self.assertEqual(self.files(), {})
            else:
                run.type("y").until("xai/grok-4.7  2s").until("launch").type("n").ended()
                self.assertTrue(set("⠋⠙⠹⠸⠼⠴⠦⠧") & set(run.seen.decode()))
                shutil.rmtree(self.store), shutil.rmtree(self.home / ".local"), (self.home / ".zshrc").unlink()
            self.assertEqual(list(temp.iterdir()), [])

    def test_a_key_as_it_is_copied(self):
        self.service("grok-4.7")
        run = self.first().type("beta\r").until("your invite")
        run.type(f"\n  \"{XAI[:6]}\n {XAI[6:]}\"  \n\n").until("(Y/n)").type("n").until("launch").type("n").ended()
        self.assertEqual(self.keys(), {self.urls["xai"]: XAI})

    def test_a_key_of_somebody_else(self):
        """It is not sent to the wrong one."""
        service = self.service("gpt-5", name="openai")
        run = self.first().type("openai\r").until("platform").type(ROUTER + "\r").until("This is a key from openrouter.")
        self.assertEqual(service.asked, [])
        run.type("\x03").ended(130)

    def test_a_key_from_the_environment(self):
        service = self.service("gpt-5", name="openai")
        run = self.terminal(OPENAI_API_KEY=PLAIN).until("Esc leaves").type("openai\r").until("Enter takes OPENAI_API_KEY").type("\r").until("(Y/n)").type("n").until("launch").type("n")
        self.assertIn("key: OPENAI_API_KEY\n  ✓ openai/gpt-5", run.ended())
        self.assertEqual(self.config()["models"], {"openai/gpt-5": {"base_url": service.url, "model": "gpt-5", "key_env": "OPENAI_API_KEY"}})
        self.assertFalse((self.store / "keys.json").exists())
        self.assertNotIn(PLAIN.encode(), run.seen)

    def test_wrong_key_then_the_right_one(self):
        for name, start in (("xai", "beta\r"), ("openai", "openai\r")):  # one tells it when the model is asked, one with the list
            self.service("grok-4.7", name=name)
            run = self.first().type(start).until("Esc goes back").type("wrong\r").until("This key is not accepted.")
            run.until("Esc goes back").type("old\r").until("has expired or is switched off.")
            time.sleep(0.3)
            run.type(PLAIN + "\r").until("(Y/n)").type("n").until("launch").type("n")
            self.assertIn("/grok-4.7\n", run.ended())
            self.remove()

    def test_enter_on_an_empty_key(self):
        run = self.first().type("beta\r").until("your invite").type("\r\r\r")
        time.sleep(0.6)
        self.assertIn("Beta key\n  key:", run.screen.text())
        run.type("\x1b").until("Esc leaves").type("\x1b").ended(1)
        self.assertEqual(self.files(), {})

    def test_a_long_list_in_a_narrow_window(self):
        self.service(*[f"model-{n:02}" for n in range(30)], "notool-1", name="openai")
        run = self.first(wide=39).type("openai\r").until("platform").type(PLAIN + "\r").until("> model-01")
        self.assertEqual(len(re.findall("model-", run.screen.text())), 8)
        run.type("\x1b[A").until("31/31").type("zz").until("not in the list").type("\x7f\x7fnotool\r").until("cannot use")
        run.type("-17").until("> model-17").type("\r").until("(Y/n)").type("n").until("launch").type("n")
        self.assertIn(" ✓ openai/model-17", run.ended())
        self.assertTrue(all(len(row) < 39 for row in run.screen.text().splitlines()))
        self.assertIn("\nNutrition Facts\n", run.screen.text())

    def test_the_window_changes(self):
        """Narrower and wider in the middle of a question: no torn or doubled rows."""
        self.service("gpt-5", "gpt-4", name="openai")
        run = self.first(wide=90).type("anthr").until("doesn't allow it")
        for wide in (30, 60, 24, 90):
            run.resize(wide)
            time.sleep(0.5)
            run.read(0.1)
            text = run.screen.text()
            self.assertEqual((text.count("Choose a mo"), text.count("anthropic"), text.count("custom")), (1, 1, 1), text)
        run.type("\x7f" * 5 + "openai\r").until("platform").resize(24)
        run.type("x" * 60)
        time.sleep(0.5)
        run.read(0.1)
        self.assertEqual(run.screen.text().count("key"), 2, run.screen.text())  # the field, and api-keys below it
        run.type("\x03").ended(130)

    # ---- an address of one's own ----

    def custom(self, address, key="\r", **more):
        return self.first(**more).type("custom\r").until("localhost:1234").type(address + "\r").until("if there is none").type(key)

    def end(self, run, patches="n"):
        return run.until("base patches?").type(patches).until("launch").type("n").ended()

    def test_custom_with_a_name(self):
        """An address that tells nothing: the name is asked for, and what cannot be one is refused."""
        service = Service("qwen4", keys=None)
        self.addCleanup(service.close)
        run = self.custom(f"127.0.0.1:{service.port}").until("provider name:").type("my/box\r").until("Only letters").type("\x7f" * 6 + "My Box\r")
        said = self.end(run)
        self.assertIn(f"Choose a model provider: custom\n  address: http://127.0.0.1:{service.port}\n", said)
        self.assertIn("  provider name: my-box\n  ✓ my-box/qwen4\n", said)
        self.assertEqual(self.config(), {"model": "my-box/qwen4", "models": {"my-box/qwen4": {"base_url": service.url, "model": "qwen4"}}})
        run = self.custom(service.url).until("provider name: my-box").type("\x7f" * 6 + "den\r")  # the second time: another name for the same
        self.end(run)
        self.assertEqual(self.config(), {"model": "den/qwen4", "models": {"den/qwen4": {"base_url": service.url, "model": "qwen4"}}})
        m = boot(self.store)
        self.assertEqual((m.config()["model"], m.piece("model").settings({"model": "den/qwen4"})[0]["model"]), ("den/qwen4", "qwen4"))
        m.new_agent()
        self.assertEqual([row[0] for row in m.piece("user")._models()], ["den/qwen4"])

    def test_custom_with_a_known_port(self):
        here = self.here("ollama", "Ollama", "qwen-plain", "qwen3:8b", ollama=4096)
        run = self.custom(f"localhost:{here.port}/v1").until("provider name: ollama")
        said = self.end(run.type("\r"))
        self.assertIn("✓ ollama/qwen3:8b\n    ! Ollama gives this model only 4096 tokens.", said)
        self.assertNotIn("qwen-plain", said)

    def test_custom_without_a_list(self):
        """The model's name is asked for and sent as it is; of a file only the name is shown."""
        service = Service("x", listing="denied")
        self.addCleanup(service.close)
        run = self.custom(service.url, PLAIN + "\r").until("provider name:").type("box\r").until("model name:").type("/data/Big Model.gguf\r")
        self.assertIn("✓ box/Big Model\n", self.end(run))
        self.assertEqual(self.config()["models"], {"box/Big Model": {"base_url": service.url, "model": "/data/Big Model.gguf"}})
        self.assertEqual(self.keys(), {service.url: PLAIN})

    def test_custom_names_that_meet(self):
        one, two = Service("a", "b", keys=None), Service("a", keys=None)
        self.addCleanup(one.close), self.addCleanup(two.close)
        for name in ("a", "b"):
            self.run_it("--base-url", one.url, "--model", name, "--provider", "box")
        self.assertEqual(set(self.config()["models"]), {"box/a", "box/b"})
        self.assertEqual(self.run_it("--base-url", two.url, "--provider", "box", code=5)[1]["error"], "name")
        run = self.custom(two.url).until("provider name:").type("box\r").until("Replace it? (y/N)").type("\r").until("provider name:").type("den\r")
        self.end(run)
        self.assertEqual({name: entry["base_url"] for name, entry in self.config()["models"].items()}, {"box/a": one.url, "box/b": one.url, "den/a": two.url})

    # ---- Anthropic's format ----

    def messages(self, name="", **more):
        """A server that speaks only that; it lets the model call as setup wants it."""
        ready, ok = [{"type": "tool_use", "id": "toolu_1", "name": "ready", "input": {}}], [{"type": "text", "text": "ok"}]
        server = Messages(*[ready, ok] * 9, **more)
        self.addCleanup(server.close)
        self.urls.update({name: server.url} if name else {})
        return server

    def test_anthropic(self):
        server = self.messages("anthropic")
        said = self.end(self.first().type("claude\r").until("platform.claude.com").type("k\r").until("> claude-").type("claude-b\r"))
        self.assertIn("✓ anthropic/claude-b\n", said)
        entry = {"base_url": server.url, "model": "claude-b", "format": "anthropic", "max_tokens": 32000, "context": 200000}
        self.assertEqual(self.config(), {"model": "anthropic/claude-b", "models": {"anthropic/claude-b": entry}})
        del entry["format"], entry["context"], entry["max_tokens"]  # as it was until now: keep moves it over
        (self.store / "config.json").write_text(json.dumps({"model": "anthropic/claude-b", "models": {"anthropic/claude-b": {**entry, "temperature": 0.2}}}))
        self.end(self.terminal().until("> keep anthropic/claude-b").type("\r"))
        self.assertEqual(self.config()["models"]["anthropic/claude-b"], {**entry, "temperature": 0.2, "format": "anthropic"})
        self.assertEqual(self.run_it("--service", "anthropic", "--key-stdin", text="wrong", code=4)[1]["error"], "key")

    def test_an_older_anthropic_model(self):
        self.messages("anthropic", old=True)
        self.run_it("--service", "anthropic", "--model", "claude-a", "--key-stdin", text="k")
        self.assertEqual(self.config()["models"]["anthropic/claude-a"]["thinking"], {"type": "disabled"})

    def test_the_format_of_a_custom_server(self):
        """Its list tells it, else a try does; what speaks both gets chat completions."""
        server = self.messages()
        said = self.end(self.custom(server.url[:-3], "k\r").until("provider name").type("box\r").until("> claude-").type("\r"))
        self.assertRegex(said, "✓ box/claude-[ab]")
        self.assertEqual({(one["format"], one["base_url"]) for one in self.config()["models"].values()}, {("anthropic", server.url)})
        self.remove()
        server = self.messages(listed=False)
        self.run_it("--base-url", server.url, "--provider", "box", "--model", "claude-x", "--key-stdin", text="k")
        self.assertEqual(self.config()["models"]["box/claude-x"]["format"], "anthropic")
        server = self.messages(listed=False)
        self.run_it("--base-url", server.url, "--provider", "den", "--model", "claude-x", "--format", "anthropic", "--key-stdin", text="k")
        self.assertEqual(self.config()["models"]["den/claude-x"]["format"], "anthropic")
        server.steps = [{"code": 400, "text": "no"}] * 2 + server.steps
        self.remove()
        run = self.custom(server.url, "k\r").until("provider name").type("hut\r").until("model name").type("y\r").until("> openai").type("\x0e").until("> anthropic").type("\r")
        said = self.end(run)
        self.assertIn("format: anthropic\n", said)
        self.assertEqual(self.config()["models"]["hut/y"]["format"], "anthropic")

    # ---- the second time, and the end ----

    def test_the_second_time(self):
        self.service("gpt-6.2-sol", "gpt-6-luna", "gpt-5", name="openai")
        self.end(self.first().type("openai\r").until("openai.com").type(PLAIN + "\r").until("> gpt-6.2-sol").type("\r"), "y")
        before = self.files()
        run = self.terminal(PATH=f"/usr/bin:/bin:{self.home}/.local/bin").until("> keep openai/gpt-6.2-sol").type("\r").until("(Y/n)").type("\r").until("launch").type("n")
        self.assertTrue(run.ended().endswith("Choose a model provider: keep openai/gpt-6.2-sol\n\nDo you want to get base patches? yes\n\nsetup complete\n\n"
                                             "Do you want to launch your monolith now? no\nmono"))
        self.assertEqual(self.files(), before)
        run = self.terminal().until("keep").type("openai\r").until("Enter keeps the old one").type("\r").until("> gpt").type("luna\r")
        self.end(run, "y")
        same = lambda files: {name: text for name, text in files.items() if "config" not in name and "setup.json" not in name}
        self.assertEqual(same(self.files()), same(before))
        self.assertEqual(self.config(), {"model": "openai/gpt-6-luna", "models": {f"openai/{name}": {"base_url": self.urls["openai"], "model": name} for name in ("gpt-6.2-sol", "gpt-6-luna")}})

    def test_patches(self):
        """No: nothing is there. Yes: the piece is. No again: gone with all it kept, but a version of one's own goes to the history."""
        self.service("grok-4.7")
        own, mark = self.store / "pieces/update.py", self.store / "update"
        self.end(self.first().type("beta\r").until("your invite").type(XAI + "\r"))
        self.assertFalse(mark.exists())
        self.assertNotIn("update", boot(self.store).s["source"])
        self.end(self.terminal().until("keep").type("\r").until("(y/N)"), "y")
        self.assertIn("update", boot(self.store).s["base"])
        self.assertIn("base patches? no\n  ✓ base patches  removed\n", self.end(self.terminal().until("keep").type("\r").until("(Y/n)")))
        self.assertFalse(mark.exists())
        self.assertEqual(self.run_it("--updates", "yes")[1], {"ok": True, "updates": True})
        own.parent.mkdir()
        own.write_text("mine")
        self.assertIn("your own version is kept in ~/.monolith/history/update", self.run_it("--updates", "no")[0])
        self.assertEqual([path for path in self.files() if "update" in path], [".monolith/history/update/0001.py"])
        self.urls["nogit"] = ""
        run = self.terminal().until("not used by this copy|missing").until("keep").type("\r").until("launch").type("n")
        self.assertNotIn("Do you want to get", run.ended())
        self.run_it("--updates", "yes", code=9)

    def test_the_label(self):
        """All edges are aligned, the numbers are those of the program, and it stands above the question in a small window."""
        self.service("grok-4.7")
        run = self.first().type("beta\r").until("your invite").type(XAI + "\r").until("(Y/n)").type("y").until("launch")
        text = run.screen.text()
        rows = [row for row in text.splitlines() if row[:1] in "┌│└" and row]
        self.assertEqual({len(row) for row in rows}, {40})
        self.assertLessEqual(len(text[text.index("setup complete"):].splitlines()), 24)
        self.assertLess(text.index("\n  try:  use the Nord colors\n"), text.index("Do you want to launch"))
        pieces = [path.read_text() for path in (ROOT / "monolith/pieces").glob("*.py")]
        self.assertRegex(text, rf"Serving size +{len(pieces)} pieces │")
        tools = [tool["function"]["name"] for tool in boot(self.home / "other").offer({})]
        self.assertRegex(text, rf"Built-in tools +{len(tools)} │")
        for word in ("mcp", "plugin", "skill", "telemetry"):  # what it calls 0 is not there
            self.assertFalse([one for one in pieces if re.search(rf"\b{word}", one, re.I)], word)
        small = " ".join(re.sub("[│\n]", " ", text).split())
        self.assertIn("go to a server on this computer. Looks at GitHub once a day", small)
        self.assertIn("Changes files here unasked.", small)
        self.assertIn("Do you want to get base patches? yes\n", run.type("\x03").ended())  # nothing is lost
        self.assertTrue((self.home / ".local/bin/mono").exists())

    def test_launch(self):
        """Mono starts in the same terminal, in the folder where the wizard was started."""
        self.service("grok-4.7")
        run = self.first().type("beta\r").until("your invite").type(XAI + "\r").until("(Y/n)").type("n").until("launch").type("\r")
        end = time.monotonic() + 20
        while b"\x1b[?1049h" not in run.seen or b"grok-4.7 \xc2\xb7" not in run.seen:
            self.assertLess(time.monotonic(), end)
            run.read(0.05)
        self.assertIn("next time type mono in a new window", run.seen.split(b"\x1b[?1049h")[0].decode())
        if Path.cwd().is_relative_to(ROOT):
            self.assertIn("in your home folder, not in Mono's own", run.seen.decode())
        run.type("\x03")
        time.sleep(0.3)
        run.type("\x03")
        while not select.select([run.report], [], [], 0)[0]:
            self.assertLess(time.monotonic(), end + 20)
            run.read(0.05)
        self.assertEqual(int(run.report.readline()), 0)

    def test_a_simple_terminal(self):
        self.service("grok-4.7")
        number = 1 + re.findall(r'^    of\("(\w+)"', (ROOT / "setup").read_text(), re.M).index("xai")
        for env in ({"TERM": "dumb"}, {"NO_COLOR": "1"}, {"PYTHONIOENCODING": "ascii"}):
            run = self.terminal(**env).until("Number" if "TERM" in env else "Esc leaves").type(f"{number}\n" if "TERM" in env else "beta\r").until("your invite").type(XAI + "\n").until("(Y/n)")
            run.type("n\n" if "TERM" in env else "n")
            said = run.ended() if "TERM" in env else run.until("launch").type("n").ended()
            self.assertIn("xai/grok-4.7", said)
            self.assertNotRegex(run.seen.decode("utf-8", "ignore"), {"TERM": r"\x1b", "NO_COLOR": r"\x1b\[\d*m"}.get([*env][0], "[^\x00-\x7f]"))
            self.assertNotIn(XAI.encode(), run.seen)
            self.remove()

    # ---- for agents ----

    def test_options(self):
        self.service("gpt-6.2-sol", "gpt-6-luna", name="openai")
        said, last = self.run_it("--service", "openai", "--key-stdin", text=f" {PLAIN}\r\n\n")
        self.assertEqual(last, {"ok": True, "command": str(self.home / ".local/bin/mono"), "model": "openai/gpt-6.2-sol", "base_url": self.urls["openai"]})
        self.assertNotIn(PLAIN, said)
        self.service("grok-4.7", listing="denied")
        self.assertEqual(self.run_it("--key-stdin", text=XAI)[1]["model"], "xai/grok-4.7")  # the key tells where it is from
        self.assertIn("Add --service", self.run_it("--key-stdin", text=PLAIN, code=8)[1]["say"])
        self.assertEqual(self.run_it("--service", "openai", "--model", "openai/gpt-6-luna")[1]["model"], "openai/gpt-6-luna")  # with the key from before
        self.assertIn("gpt-6.2-sol, gpt-6-luna", self.run_it("--service", "openai", "--model", "claude", code=6)[1]["say"])

    def test_what_goes_wrong(self):
        self.service("grok-4.7", listing="open"), self.service("notool-1", "notool-2", name="openai")
        for words, key, code, word in ((("--service", "xai"), "bad", 4, "key"), (("--service", "xai"), "", 4, "key"), (("--service", "xai"), "old", 4, "key"),
                                       (("--service", "openai"), PLAIN, 6, "model"), (("--service", "anthropic"), PLAIN, 7, "unreachable"),
                                       (("--service", "local"), "", 7, "unreachable"), (("--base-url", "127.0.0.1:9"), "", 7, "unreachable")):
            with self.subTest(words=words, key=key):
                said, last = self.run_it(*words, "--key-stdin", text=key, code=code)
                self.assertEqual((last["ok"], last["error"]), (False, word))
                self.assertNotIn(key if len(key) > 3 else "\0", said)
        self.assertEqual(self.run_it(code=8)[1]["error"], "question")
        self.assertEqual(self.files(), {})

    def test_no_credit_and_too_many_requests_are_kept(self):
        """Some services show a key only once: it must not have to be copied again."""
        for name in ("xai", "openai"):
            self.service("grok-4.7", "gpt-6-sol", name=name, listing="open" if name == "openai" else "")
            for key, words in (("broke", "has no credit left. Add some: "), ("busy", "Too many requests for the moment. Wait")):
                said, last = self.run_it("--service", name, "--key-stdin", text=key)
                self.assertIn(words, last["note"])
                self.assertNotIn("works\n", said)
                self.assertEqual(self.keys()[self.urls[name]], key)

    def test_what_is_missing_is_said_at_the_end(self):
        self.service("grok-4.7")
        run = self.first().type("beta\r").until("your invite").type("broke\r").until("base patches?").type("n").until("launch")
        said = run.screen.text()
        self.assertNotIn("setup complete", said)
        self.assertIn("has no credit left. Add some", said)
        self.assertIn("set up, but the model does not answer yet\n  When what is missing above is there, it works", said)
        self.assertIn("Nutrition Facts", said)  # the label, without the row that asks the model
        self.assertNotIn("try:  ", said)
        run.type("n").ended()
        self.assertEqual(self.config()["model"], "xai/grok-4.7")

    def test_effort(self):
        self.service("gpt-6-sol-effort", name="openai")
        self.run_it("--service", "openai", "--key-stdin", text=PLAIN)
        self.assertEqual(self.config()["models"]["openai/gpt-6-sol-effort"]["reasoning_effort"], "none")

    # ---- what is written ----

    def test_an_existing_config_stays(self):
        self.store.mkdir()
        old = {"yes": "chat", "model": "mine", "models": {"mine": {"base_url": "http://127.0.0.1:9/v1", "model": "a", "temperature": 0.2},
                                                          "openai": {"base_url": "http://127.0.0.1:9/v2", "model": "b"}}}
        (self.store / "config.json").write_text(json.dumps(old))
        (self.home / ".zshrc").write_text("alias a=b")  # no line end
        self.service("gpt-6-sol", name="openai")
        self.run_it("--service", "openai", "--key-stdin", text=PLAIN)
        self.assertEqual(self.config(), {**old, "model": "openai/gpt-6-sol", "models": {**old["models"], "openai/gpt-6-sol": {"base_url": self.urls["openai"], "model": "gpt-6-sol"}}})
        self.assertRegex((self.home / ".zshrc").read_text(), f"^alias a=b\nexport PATH=.*{MARK}\n$")
        self.run_it("--service", "openai")
        self.assertEqual(self.remove(), "Removed. Your chats and tools are still in ~/.monolith.\n")
        self.assertEqual({name: text if "json" not in name else json.loads(text) for name, text in self.files().items()},
                         {".zshrc": "alias a=b", ".monolith/config.json": old})

    def test_a_model_that_is_there_is_updated(self):
        self.store.mkdir()
        self.service("gpt-6-sol", name="openai")
        old = {"model": "big", "models": {"big": {"base_url": "https://b.example/v1", "model": "b"}, "other": {"base_url": self.urls["openai"], "model": "gpt-6-sol", "temperature": 0.2}}}
        (self.store / "config.json").write_text(json.dumps(old))
        self.run_it("--service", "openai", "--key-stdin", text=PLAIN)
        self.assertEqual(self.config(), {"model": "openai/gpt-6-sol", "models": {"big": old["models"]["big"], "openai/gpt-6-sol": old["models"]["other"]}})
        self.remove()
        self.assertEqual(self.config(), old)

    def test_remove_leaves_nothing(self):
        self.service("grok-4.7")
        self.run_it("--service", "xai", "--key-stdin", text=XAI)
        for _ in range(2):
            self.remove()
            self.assertEqual(list(self.home.iterdir()), [])

    def test_damaged_or_foreign_files(self):
        self.service("grok-4.7")
        for path, text in ((self.store / "config.json", "{oops"), (self.home / ".local/bin/mono", "#!/bin/sh\necho mine\n")):
            path.parent.mkdir(parents=True)
            path.write_text(text)
            self.run_it("--service", "xai", "--key-stdin", text=XAI, code=9)
            self.assertEqual(self.files(), {str(path.relative_to(self.home)): text})
            path.unlink()

    def test_the_profile_of_each_shell(self):
        self.service("grok-4.7")
        bash = ".bash_profile" if sys.platform == "darwin" else ".bashrc"
        for shell, name in (("/bin/zsh", ".zshrc"), ("/bin/bash", bash), ("/opt/fish", ".config/fish/config.fish"), ("/bin/ksh", ".profile")):
            said, _ = self.run_it("--service", "xai", "--key-stdin", text=XAI, env={"SHELL": shell})
            self.assertIn(f"one line added to ~/{name}", said)
            self.assertEqual((self.home / name).read_text().startswith("set -gx PATH $PATH $HOME/.local/bin"), "fish" in shell)
            if "fish" not in shell:
                found = subprocess.run(["/bin/bash", "-c", f". '{self.home / name}'; command -v mono"], capture_output=True, text=True, env=self.env)
                self.assertEqual(found.stdout.strip(), str(self.home / ".local/bin/mono"))
            self.remove()
            self.assertEqual(self.files(), {})

    # ---- the first half, in sh ----

    def test_it_finds_a_python(self):
        """An old python3 is first in PATH, and one that is new enough stands elsewhere."""
        old, new = self.home / "old", self.home / ".local/bin"
        old.mkdir(), new.mkdir(parents=True)
        (old / "python3").write_text("#!/bin/sh\nexit 1\n"), (old / "python3").chmod(0o755)
        text = (ROOT / "setup").read_text()
        head = re.sub(r"(/opt/homebrew|/usr/local|/opt/local|/Library/Frameworks" + "|/usr/bin" * (sys.platform != "darwin") + ")/", "/nowhere/", text.split('":"""')[0]) + '":"""\nprint("found")\n'
        script = self.home / "setup"
        script.write_text(head)
        for path in (str(old), "", *["/usr/bin:/bin"] * (sys.platform == "darwin")):  # elsewhere a good one may stand there
            run = lambda: subprocess.run(["/bin/sh", str(script)], capture_output=True, text=True, stdin=subprocess.DEVNULL, env={"HOME": str(self.home), "PATH": path})
            done = run()
            self.assertEqual((done.returncode, done.stderr), (3, ""), done.stdout)
            self.assertIn("then run setup again: https://www.python.org/downloads/" if sys.platform == "darwin" or not path else "newer. ", done.stdout)
            self.assertEqual(json.loads(done.stdout.splitlines()[-1])["error"], "python")
            (new / "python3.12").symlink_to(sys.executable)
            self.assertEqual(run().stdout, "found\n")
            (new / "python3.12").unlink()

    def test_the_texts_fit(self):
        """What the README and SETUP.md say is what there is, and no other address is named."""
        source, guide, readme = [(ROOT / name).read_text() for name in ("setup", "SETUP.md", "README.md")]
        self.assertIn("git clone https://github.com/exoad/monolith-beta ~/monolith && ~/monolith/setup\n", readme)
        self.assertIn("Set up https://github.com/exoad/monolith-beta for me. Follow SETUP.md.\n", readme)
        for text in (source, guide, readme):
            self.assertNotRegex(text, r"exoad/monolith(?!-beta)")
        for option in set(re.findall(r"--[a-z][\w-]+", guide)):
            self.assertIn(f'"{option}"', source)
        for name in re.findall(r"`([a-z]+)`(?=[,. (])", re.search("- Services: .*", guide)[0]):
            self.assertIn(f'of("{name}"', source)
        for code, word in re.findall(r"^\| (\d) +\| `(\w+)`", guide, re.M):
            self.assertIn({"3": "exit 3"}.get(code, f'"{word}": {code}'), source)

    def test_it_starts_as_a_program(self):
        done = subprocess.run([str(ROOT / "setup"), "--help"], capture_output=True, text=True, env={"HOME": str(self.home), "PATH": ""})
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertIn("--key-stdin", done.stdout)

    # ---- the key in Monolith itself ----

    def test_the_agent_must_ask(self):
        env, cwd, begin, start = dict(os.environ), os.getcwd(), subprocess.Popen.__init__, threading.Thread.start
        temp = tempfile.tempdir
        self.addCleanup(lambda: (os.environ.clear(), os.environ.update(env), os.chdir(cwd), setattr(tempfile, "tempdir", temp),
                                 setattr(subprocess.Popen, "__init__", begin), setattr(threading.Thread, "start", start)))
        os.environ["HOME"] = str(self.home)
        self.store.mkdir()
        (self.store / "keys.json").write_text(json.dumps({"https://a.example/v1": "plainword"}))
        os.chdir(self.home)
        m = boot(self.store)
        private = m.piece("guard").private
        for text in ("cat ~/.monolith/keys.json", "cat $HOME/.monolith/*", f"grep -r key '{self.store}'", f"{self.store}/keys.json", "cp -r ~/.monolith x",
                     "cd ~/.monolith && cat keys.json", ".monolith/keys.json"):
            self.assertTrue(private(text), text)
        for text in ("cat keys.json", "ls ~/.monolith", "cat ~/.monolith/config.json", f"{self.store}/tools.json", "grep -r key ."):
            self.assertFalse(private(text), text)
        m.config({"models": {"a": {"base_url": "https://a.example/v1/", "model": "x"}, "b": {"base_url": "https://b.example/v1", "model": "x"},
                             "c": {"base_url": "https://a.example/v1", "model": "x", "key_env": "MY_KEY"}}})
        said = lambda name: m.piece("model").settings({"model": name})[1].get("Authorization")
        self.assertEqual((said("a"), said("b"), said("c")), ("Bearer plainword", None, "Bearer plainword"))
        os.environ["MY_KEY"] = "mine"
        self.assertEqual(said("c"), "Bearer mine")

    def test_plain_words_in_mono_too(self):
        meaning = boot(self.store).piece("model").meaning
        for code, said, word in ((401, "Invalid token", "key"), (400, "Incorrect API key provided", "key"), (403, "Your API key is disabled", "key"),
                                 (403, "The team has used all available credits", "credit"), (429, "insufficient_quota", "credit"), (402, "", "credit"),
                                 (429, "slow down", "busy"), (403, "permission-denied", ""), (500, "", ""), (400, "invalid key 'x' in the tool schema", "")):
            self.assertEqual(meaning(code, said)[0], word, said)


if __name__ == "__main__":
    unittest.main()
