"""setup, as the least patient user would run it: a new home folder, local fakes as services, a pseudo terminal."""
import fcntl, http.server, json, os, pty, re, select, shutil, signal, struct, subprocess, sys, tempfile, termios, threading, time, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
from test_core import boot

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

    def feed(self, text):
        for part in re.findall(r"\x1b\[\??[\d;]*[A-Za-z]|.", text, re.S):
            if part[0] == "\x1b" and len(part) > 1:
                number, kind = re.sub(r"\D", "", part), part[-1]
                if kind == "m":
                    self.style = "" if number in ("", "0") else number
                elif kind == "A":
                    self.y = max(0, self.y - int(number or 1))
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

    def __init__(self, test, words, env, wide=80):
        self.master, self.slave = pty.openpty()
        fcntl.ioctl(self.slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, wide, 0, 0))
        self.before, self.seen, self.wide = termios.tcgetattr(self.slave), b"", wide
        report, mine = os.pipe()  # a shell owns the terminal and outlives setup, so that the terminal can be looked at afterwards
        script = """trap : INT; /bin/sh -c 'echo $$ >&%d; exec "$@"' x "$@"; echo $? >&%d; exec sleep 99""" % (mine, mine)
        self.process = subprocess.Popen(["/bin/sh", "-c", script, "x", *words], stdin=self.slave, stdout=self.slave, stderr=self.slave, env=env,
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
        screen = Screen(self.wide)
        screen.feed(self.seen.decode("utf-8", "ignore"))
        return screen

    def until(self, text, seconds=20):
        end = time.monotonic() + seconds
        while text not in self.screen.text():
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

    def terminal(self, *words, wide=80, **env):
        return Terminal(self, self.words(*words), {**self.env, **env}, wide)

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
        """The shortest way, with a key that may only chat: Enter, paste, done."""
        service = self.service("grok-4.7", listing="denied")
        run = self.first()
        self.assertIn("█ 1 Beta key  invite only", run.screen.text())
        self.assertFalse(run.screen.caret)
        run.type("\r").until("your invite").type(XAI + "\r")
        self.assertEqual(run.ended(), "Service  Beta key\nKey      ••••••••\nModel    local/grok-4.7 works\nPATH     one line added to ~/.zshrc\n\n"
                                      "Type  ~/.local/bin/mono\n      mono  in new windows")
        self.assertNotIn(XAI.encode(), run.seen)
        self.assertEqual(self.keys(), {service.url: XAI})
        self.assertEqual((self.store / "keys.json").stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.config()["models"], {"local/grok-4.7": {"base_url": service.url, "model": "grok-4.7", "context": 128000}})
        self.assertNotIn(("GET", "/v1/models"), service.asked)
        for words in (["/bin/zsh", "-ic", "mono run 'say ok'"], ["/bin/bash", "-c", ". ~/.zshrc; mono run 'say ok'"]):  # a new window
            done = subprocess.run(words, capture_output=True, text=True, env=self.env, cwd=self.home, stdin=subprocess.DEVNULL,
                                  start_new_session=True, timeout=30)
            self.assertEqual(done.stdout.strip(), "ok", done.stderr)

    def test_arrows_numbers_and_esc(self):
        run = self.first()
        run.type("\x1b[B").until("█ 2 I have a key").type("\x1bOB").until("█ 3").type("\x1b[A\x1b[A\x1b[A").until("█ 6 Other").type("x9\x1b[C")
        run.type("4").until("platform.openai.com").type("\x1b")
        self.assertTrue(run.ended(1).endswith("Nothing was changed."))
        self.assertEqual(self.files(), {})

    def test_ctrl_c_everywhere(self):
        for typed, wait in (("", "Esc leaves"), ("\r", "your invite"), ("\rabc", "•••")):
            run = self.first().type(typed).until(wait).type("\x03")
            self.assertTrue(run.ended(130).endswith("Nothing was changed."))
        run = self.first()
        os.kill(run.pid, signal.SIGTERM)
        run.ended(143)
        self.assertEqual(self.files(), {})

    def test_a_key_as_it_is_copied(self):
        self.service("grok-4.7")
        run = self.first().type("\r").until("your invite")
        run.type(f"\n  \"{XAI[:6]}\n {XAI[6:]}\"  \n\n").until("grok-4.7 works").ended()
        self.assertEqual(self.keys(), {self.urls["xai"]: XAI})

    def test_a_key_that_is_recognized(self):
        self.service("openrouter/auto", "openrouter/auto-code", name="openrouter", listing="open"), self.service("grok-4.7", listing="denied")
        run = self.first().type("2").until("it stays hidden").type(ROUTER + "\r")
        self.assertIn("Service  OpenRouter\nKey      ••••••••\nModel    local/openrouter/auto-code works", run.ended())
        self.assertEqual(self.config()["model"], "local/openrouter/auto-code")
        run = self.terminal().until("Keep").type("3").until("it stays hidden").type(XAI + "\r")
        self.assertIn("Service  Beta key\nKey      ••••••••\nModel    local/grok-4.7 works", run.ended())

    def test_a_key_from_nobody_knows_where(self):
        self.service("gpt-6-luna", "gpt-6.2-sol", "gpt-6.1-sol", name="openai")
        run = self.first().type("2").until("it stays hidden").type(PLAIN + "\r").until("From").type("3")
        self.assertIn("Model    local/gpt-6.2-sol works", run.ended())

    def test_wrong_key_then_the_right_one(self):
        for name, start in (("xai", "1"), ("openai", "4")):  # one tells it when the model is asked, one with the list
            self.service("grok-4.7", "gpt-6-sol", name=name)
            run = self.first().type(start).until("paste it").type("wrong\r").until("This key is not accepted.")
            run.until("paste it").type("old\r").until("has expired or is switched off.")
            time.sleep(0.3)
            said = run.type(PLAIN + "\r").ended()
            self.assertIn(" works", said)
            shutil.rmtree(self.store)

    def test_enter_on_every_question(self):
        run = self.first().type("\r").until("your invite").type("\r").until("Copy a key from your invite, then paste it here.").type("\r\r")
        time.sleep(0.5)
        self.assertTrue(run.type("\x1b").ended(1).endswith("Nothing was changed."))
        self.assertEqual(self.files(), {})

    def test_what_runs_here_comes_first(self):
        here = self.here("ollama", "Ollama", "qwen-plain", "qwen3:8b", ollama=4096)
        self.local.append(("vllm", "vLLM", 9))
        run = self.first()
        self.assertIn("█ 1 Ollama  on this computer\n  2 Beta key", run.screen.text())
        said = run.type("\r").ended()
        self.assertIn("Model    local/qwen3:8b works", said)
        self.assertIn("Ollama gives this model only 4096 tokens.", said)
        self.assertEqual(self.config()["models"]["local/qwen3:8b"], {"base_url": here.url, "model": "qwen3:8b", "context": 4096})
        self.assertFalse((self.store / "keys.json").exists())

    def test_a_long_list(self):
        self.here("vllm", "vLLM", *[f"model-{n:02}" for n in range(30)], "notool-1")
        run = self.first(wide=40).type("\r").until("type to search")
        self.assertEqual(len(re.findall("model-", run.screen.text())), 8)
        run.type("\x1b[A").until("31/31").type("zz").until("nothing matches").type("\x7f\x7fnotool\r").until("cannot use tools")
        run.type("-17").until("█ model-17").type("\r")
        self.assertIn("Model    local/model-17 works", run.ended())
        self.assertTrue(all(len(row) < 40 for row in run.screen.text().splitlines()))

    def test_another_address(self):
        service = self.service("m-1", name="none", keys=None)
        run = self.first().type("6").until("https://host").type(service.url[7:-3] + "\r").until("if there is none").type("\r")
        self.assertIn("m-1 works", run.ended())
        self.assertEqual([one["base_url"] for one in self.config()["models"].values()], [service.url])

    def test_the_second_time(self):
        self.service("gpt-6.2-sol", "gpt-6-luna", "gpt-5", name="openai")
        self.first().type("4").until("openai.com").type(PLAIN + "\r").ended()
        before = self.files()
        run = self.terminal(PATH=f"/usr/bin:/bin:{self.home}/.local/bin").until("█ 1 Keep local/gpt-6.2-sol")
        self.assertEqual(run.type("\r").ended(), "Service  Keep local/gpt-6.2-sol\n\nType  mono")
        self.assertEqual(self.files(), before)
        run = self.terminal().until("Keep").type("5").until("Enter keeps the old one").type("\r").until("type to search").type("luna\r")
        self.assertIn("gpt-6-luna works", run.ended())
        same = lambda files: {name: text for name, text in files.items() if "config" not in name and "setup.json" not in name}
        self.assertEqual(same(self.files()), same(before))
        self.assertEqual(self.config(), {"model": "local/gpt-6-luna", "models": {f"local/{name}": {"base_url": self.urls["openai"], "model": name} for name in ("gpt-6.2-sol", "gpt-6-luna")}})

    def test_a_simple_terminal(self):
        self.service("grok-4.7")
        for env in ({"TERM": "dumb"}, {"NO_COLOR": "1"}, {"LANG": "C", "LC_ALL": "C"}):
            run = self.terminal(**env).until("Number" if "TERM" in env else "Esc leaves").type("\n").until("your invite").type(XAI + "\n")
            self.assertIn("grok-4.7 works", run.ended())
            self.assertNotRegex(run.seen.decode("utf-8", "ignore"), r"\x1b\[[34]\d" if "TERM" not in env else r"\x1b")
            self.assertNotIn(XAI.encode(), run.seen)
            shutil.rmtree(self.store)

    # ---- for agents ----

    def test_options(self):
        self.service("gpt-6.2-sol", "gpt-6-luna", name="openai")
        said, last = self.run_it("--service", "openai", "--key-stdin", text=f" {PLAIN}\r\n\n")
        self.assertEqual(last, {"ok": True, "command": str(self.home / ".local/bin/mono"), "model": "local/gpt-6.2-sol", "base_url": self.urls["openai"]})
        self.assertNotIn(PLAIN, said)
        self.service("grok-4.7", listing="denied")
        self.assertEqual(self.run_it("--key-stdin", text=XAI)[1]["model"], "local/grok-4.7")  # the key tells where it is from
        self.assertIn("Add --service", self.run_it("--key-stdin", text=PLAIN, code=8)[1]["say"])
        self.assertEqual(self.run_it("--service", "openai", "--model", "local/gpt-6-luna")[1]["model"], "local/gpt-6-luna")  # with the key from before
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

    def test_effort(self):
        self.service("gpt-6-sol-effort", name="openai")
        self.run_it("--service", "openai", "--key-stdin", text=PLAIN)
        self.assertEqual(self.config()["models"]["local/gpt-6-sol-effort"]["reasoning_effort"], "none")

    # ---- what is written ----

    def test_an_existing_config_stays(self):
        self.store.mkdir()
        old = {"yes": "chat", "model": "mine", "models": {"mine": {"base_url": "http://127.0.0.1:9/v1", "model": "a", "temperature": 0.2},
                                                          "openai": {"base_url": "http://127.0.0.1:9/v2", "model": "b"}}}
        (self.store / "config.json").write_text(json.dumps(old))
        (self.home / ".zshrc").write_text("alias a=b")  # no line end
        self.service("gpt-6-sol", name="openai")
        self.run_it("--service", "openai", "--key-stdin", text=PLAIN)
        self.assertEqual(self.config(), {**old, "model": "local/gpt-6-sol", "models": {**old["models"], "local/gpt-6-sol": {"base_url": self.urls["openai"], "model": "gpt-6-sol"}}})
        self.assertRegex((self.home / ".zshrc").read_text(), f"^alias a=b\nexport PATH=.*{MARK}\n$")
        self.run_it("--service", "openai")
        self.assertEqual(self.remove(), "Removed. Your chats and tools are still in ~/.monolith.\n")
        self.assertEqual({name: text if "json" not in name else json.loads(text) for name, text in self.files().items()},
                         {".zshrc": "alias a=b", ".monolith/config.json": old})

    def test_a_model_that_is_there_is_updated_in_its_place(self):
        self.store.mkdir()
        self.service("gpt-6-sol", name="openai")
        old = {"model": "big", "models": {"big": {"base_url": "https://b.example/v1", "model": "b"}, "other": {"base_url": self.urls["openai"], "model": "gpt-6-sol", "temperature": 0.2}}}
        (self.store / "config.json").write_text(json.dumps(old))
        self.run_it("--service", "openai", "--key-stdin", text=PLAIN)
        self.assertEqual(self.config(), {**old, "model": "local/gpt-6-sol"})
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
        head = re.sub(r"(/opt/homebrew|/usr/local|/opt/local|/Library/Frameworks)/", "/nowhere/", text.split('":"""')[0]) + '":"""\nprint("found")\n'
        script = self.home / "setup"
        script.write_text(head)
        for path in (str(old), "", "/usr/bin:/bin"):
            run = lambda: subprocess.run(["/bin/sh", str(script)], capture_output=True, text=True, stdin=subprocess.DEVNULL, env={"HOME": str(self.home), "PATH": path})
            done = run()
            self.assertEqual((done.returncode, done.stderr), (3, ""), done.stdout)
            self.assertIn("Get it here, then run setup again: https://www.python.org/downloads/", done.stdout)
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
            self.assertIn(f'"name": "{name}"', source)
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
