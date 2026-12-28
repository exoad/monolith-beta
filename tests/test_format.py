"""What a provider gives beside its words goes back to it, and Anthropic's Messages format, against servers that are as strict as the docs."""
import hashlib, http.server, json, os, re, subprocess, sys, tempfile, threading, time, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from fake_server import FakeServer, rows
from test_core import boot

KNOWN = {"model", "messages", "max_tokens", "stream", "system", "tools", "thinking", "output_config", "tool_choice"}


def plain(value):
    """Without the marks of the cache and the thinking: what the check of a signature compares."""
    if isinstance(value, dict):
        return {key: plain(one) for key, one in value.items() if key != "cache_control"}
    return [plain(one) for one in value if not (isinstance(one, dict) and one.get("type") == "thinking")] if isinstance(value, list) else value


class Refused(Exception):
    pass


class Messages:
    """steps: a list of blocks, ("max_tokens" and the like, blocks), a dict for an HTTP error, or a function of the handler."""

    def __init__(self, *steps, old=False, listed=True):
        self.steps, self.requests, self.dropped, self.bodies, fake = list(steps), [], [], [], self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def answer(self, code, data):
                body = json.dumps(data).encode()
                self.send_response(code), self.send_header("Content-Length", str(len(body))), self.end_headers()
                self.wfile.write(body)

            def refuse(self, code, text, kind="invalid_request_error"):
                self.answer(code, {"type": "error", "error": {"type": kind, "message": text}})

            def do_GET(self):
                if self.headers.get("x-api-key") != "k":
                    return self.refuse(401, "invalid x-api-key", "authentication_error")
                if not listed or not self.path.startswith("/v1/models"):
                    return self.refuse(404, "Not found", "not_found_error")
                self.answer(200, {"data": [{"type": "model", "id": name, "display_name": name, "created_at": "2026-01-01T00:00:00Z", "max_input_tokens": 200000, "max_tokens": 32000}
                                           for name in ("claude-a", "claude-b")], "has_more": False})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                try:
                    if self.headers.get("x-api-key") != "k":
                        return self.refuse(401, "invalid x-api-key", "authentication_error")
                    fake.check(self, body, old)
                except Refused as error:
                    return self.refuse(400, str(error))
                fake.requests.append(body)
                step = fake.steps.pop(0) if fake.steps else [{"type": "text", "text": "done"}]
                if callable(step):
                    return step(self)
                if isinstance(step, dict):
                    return self.refuse(step["code"], step["text"], step.get("kind", "invalid_request_error"))
                why, blocks = step if isinstance(step, tuple) else ("tool_use" if any(b["type"] == "tool_use" for b in step) else "end_turn", step)
                self.send_response(200), self.end_headers()
                for event in fake.events(body, why, blocks):
                    self.wfile.write(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n".encode())
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}/v1"

    def close(self):
        self.server.shutdown(), self.server.server_close()

    def signature(self, body, before):
        return "sig-" + hashlib.sha256(json.dumps([body["model"], plain(body.get("system")), plain(body.get("tools")), plain(before)], sort_keys=True).encode()).hexdigest()

    def check(self, handler, body, old):
        def need(true, text):
            if not true:
                raise Refused(text)
        need(handler.path == "/v1/messages" and handler.headers.get("anthropic-version"), "anthropic-version: header is required")
        need("Authorization" not in handler.headers, "two keys")
        need(set(body) <= KNOWN, f"{set(body) - KNOWN}: Extra inputs are not permitted")
        need(isinstance(body.get("max_tokens"), int), "max_tokens: Field required")
        thinking = body.get("thinking") or {}
        need("block_binding" not in thinking or "thinking-binding-controls-2026-08-01" in handler.headers.get("anthropic-beta", ""), "block_binding: Extra inputs are not permitted")
        need(not old or thinking.get("type") == "disabled", "adaptive thinking is not supported on this model")
        need(not old or not any("eager_input_streaming" in tool for tool in body.get("tools", [])), "eager_input_streaming: Extra inputs are not permitted")
        need(json.dumps(body).count('"cache_control"') <= 4, "too many cache_control")
        for tool in body.get("tools", []):
            need(re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", tool["name"]) and tool["input_schema"]["type"] == "object", "tools: wrong")
        messages, used, open_ = body["messages"], set(), []
        need(messages and messages[0]["role"] == "user" and messages[-1]["role"] == "user", "messages: first and last must be of the user")
        for i, message in enumerate(messages):
            content = message["content"]
            need(message["role"] == ("user", "assistant")[i % 2], "messages: roles must alternate")
            need(isinstance(content, list) and content, "messages: content is empty")
            need(all(b["type"] != "text" or b["text"].strip() for b in content), "text content blocks must be non-empty")
            results = [b["tool_use_id"] for b in content if b["type"] == "tool_result"]
            need([b["type"] for b in content[:len(results)]] == ["tool_result"] * len(results), "tool_result must come first")
            need(sorted(results) == sorted(open_), f"messages.{i}: tool_use ids were found without tool_result blocks immediately after")
            open_ = [b["id"] for b in content if b["type"] == "tool_use"]
            need(all(re.fullmatch(r"[a-zA-Z0-9_-]+", one) for one in open_) and not used & set(open_) and len(set(open_)) == len(open_), "tool_use ids must be unique")
            need(all(isinstance(b["input"], dict) for b in content if b["type"] == "tool_use"), "input: must be an object")
            used |= set(open_)
            for at, b in enumerate(content):
                if b["type"] == "thinking" and b["signature"] != self.signature(body, [*messages[:i], {"role": "assistant", "content": content[:at]}]):
                    need(thinking.get("block_binding", {}).get("prefix_mismatch_behavior") == "drop_block", "The block is bound to a different conversation")
                    self.dropped.append((len(self.requests), i))

    def events(self, body, why, blocks):
        yield {"type": "message_start", "message": {"id": "m", "content": [], "usage": {"input_tokens": 10, "cache_creation_input_tokens": 200, "cache_read_input_tokens": 3000, "output_tokens": 1}}}
        yield {"type": "ping"}
        for index, block in enumerate(blocks):
            kind = block["type"]
            whole = {"text": block.get("text"), "thinking": block.get("thinking"), "tool_use": json.dumps(block.get("input"))}[kind]
            whole = block.get("raw", whole)
            yield {"type": "content_block_start", "index": index, "content_block": {"type": kind, **({"id": block["id"], "name": block["name"], "input": {}} if kind == "tool_use" else {kind: ""}), **({"signature": ""} if kind == "thinking" else {})}}
            delta, field = {"text": ("text_delta", "text"), "thinking": ("thinking_delta", "thinking"), "tool_use": ("input_json_delta", "partial_json")}[kind]
            for at in range(0, max(1, len(whole)), 5):
                yield {"type": "content_block_delta", "index": index, "delta": {"type": delta, field: whole[at:at + 5]}}
            if kind == "thinking":
                before = [*body["messages"], {"role": "assistant", "content": [self.made(b) for b in blocks[:index]]}]
                yield {"type": "content_block_delta", "index": index, "delta": {"type": "signature_delta", "signature": self.signature(body, before)}}
            yield {"type": "content_block_stop", "index": index}
        yield {"type": "message_delta", "delta": {"stop_reason": why, "stop_sequence": None, "stop_details": {"type": "refusal", "category": "cyber", "explanation": "No."} if why == "refusal" else None}, "usage": {"output_tokens": 90}}
        yield {"type": "message_stop"}

    @staticmethod
    def made(block):
        return {key: value for key, value in block.items() if key != "raw"}


def think(text="hmm"):
    return {"type": "thinking", "thinking": text}


def say(text):
    return {"type": "text", "text": text}


def run(code, id):
    return {"type": "tool_use", "id": id, "name": "python", "input": {"code": code, "note": "n"}}


class Format(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=os.name == "nt")
        self.addCleanup(folder.cleanup)
        self.home, cwd, out, err = Path(folder.name).resolve() / "home", os.getcwd(), sys.stdout, sys.stderr
        env, start, begin = dict(os.environ), threading.Thread.start, subprocess.Popen.__init__
        (self.home / "work").mkdir(parents=True)
        os.chdir(self.home / "work")
        self.addCleanup(lambda: (os.chdir(cwd), setattr(sys, "stdout", out), setattr(sys, "stderr", err), os.environ.clear(), os.environ.update(env),
                                 setattr(threading.Thread, "start", start), setattr(subprocess.Popen, "__init__", begin)))

    def start(self, *steps, other=(), old=False, **more):
        self.a, self.o = Messages(*steps, old=old), FakeServer(*other)
        self.addCleanup(self.a.close), self.addCleanup(self.o.close)
        os.environ["AK"] = "k"
        a = {"base_url": self.a.url, "format": "anthropic", "key_env": "AK", "context": 200000, **more}
        self.m = boot(self.home)
        self.m.config({"model": "a/claude-a", "models": {"a/claude-a": {**a, "model": "claude-a"}, "a/claude-b": {**a, "model": "claude-b"}, "o/gpt": {"base_url": self.o.url, "model": "gpt", "context": 100000}}})
        self.agent = self.m.new_agent()
        return self.m

    def turn(self, text="go", wrong=()):
        self.m.turn(self.agent, text)
        said = [x["text"] for x in self.agent["items"] if x["kind"] == "notice" and x["error"]]
        self.assertEqual(said, list(wrong))
        return next((x["text"] for x in reversed(self.agent["items"]) if x["kind"] == "text"), "")

    def test_calls_and_thinking(self):
        """One call, two at once, then the answer; the thinking is seen, and goes back as it came."""
        self.start([think("first I look"), say("Looking."), run("x = 2", "toolu_1")], [think(""), run("print(x)", "toolu_2"), run("print(x * 21)", "toolu_3")], [say("It is 42.")], [say("Bye.")])
        self.assertEqual(self.turn(), "It is 42.")
        self.assertEqual(self.turn("thanks"), "Bye.")
        self.assertEqual(self.a.dropped, [])
        body = self.a.requests[2]
        self.assertEqual([b["type"] for b in body["messages"][1]["content"]], ["thinking", "text", "tool_use"])
        self.assertEqual(body["messages"][1]["content"][0]["thinking"], "first I look")
        self.assertEqual([(b["tool_use_id"], b["content"].strip()) for b in body["messages"][4]["content"]], [("toolu_2", "2"), ("toolu_3", "42")])
        self.assertIn("first I look", [x["text"] for x in self.agent["items"] if x["kind"] == "thought"])
        self.assertEqual((body["max_tokens"], body["thinking"]["type"], body["stream"]), (64000, "adaptive", True))
        self.assertTrue(body["system"][0]["text"].startswith("You are Monolith"))
        self.assertEqual({tool["name"] for tool in body["tools"]}, {"make", "python"})
        self.assertIn("cache_control", body["system"][0])
        self.assertIn("cache_control", body["messages"][-1]["content"][-1])
        self.assertNotIn("cache_control", json.dumps(body["messages"][:-1]))
        self.assertEqual(self.agent["percent"], round(100 * (10 + 200 + 3000 + 90) / 200000))

    def test_what_changes_in_a_chat(self):
        """A tool that is made changes the prompt and the tools: old thinking does not fit any more, and the chat goes on."""
        self.start([think(), run("def double(n):\n    return 2 * n\nprint(double(4))", "toolu_1")], [{"type": "tool_use", "id": "toolu_2", "name": "make", "input": {"name": "double", "note": "n"}}],
                   [think(), {"type": "tool_use", "id": "toolu_3", "name": "double", "input": {"n": 21}}], [say("42")])
        self.assertEqual(self.turn(), "42")
        self.assertEqual({at for _, at in self.a.dropped}, {1})  # the first is dropped, the one after the change fits

    def test_broken_and_cut_calls(self):
        self.start([{**run("", "toolu_1"), "raw": '{"code": "print(1'}], ("max_tokens", [{**run("", "toolu_2"), "raw": '{"code": "pri'}]), ("model_context_window_exceeded", [say("Too mu")]))
        self.turn(wrong=["This answer is cut off: it reached the length limit of the model."])
        results = [b["content"] for m in self.a.requests[-1]["messages"] for b in m["content"] if b["type"] == "tool_result"]
        self.assertIn("broken JSON", results[0])
        self.assertIn("cut off at the output limit", results[1])

    def test_errors(self):
        """Overloaded, before the stream or in it: again. A refusal is told. Too long: shortened."""
        def later(handler):
            handler.send_response(200), handler.end_headers()
            handler.wfile.write(b'event: error\ndata: {"type": "error", "error": {"type": "overloaded_error", "message": "Overloaded"}}\n\n')
        self.start({"code": 529, "text": "Overloaded", "kind": "overloaded_error"}, later, [say("Here.")])
        self.assertEqual(self.turn(), "Here.")  # after 2 and 4 seconds
        self.a.steps = [("refusal", [say("I")])]
        self.turn("two", ["The model declined this (cyber). No."])
        self.agent["items"].clear()
        self.a.steps = [{"code": 400, "text": "prompt is too long: 210000 tokens > 200000 maximum"}, [say("Short.")], [say("Fits.")]]
        self.assertIn(self.turn("three"), ("Fits.", "Short."))
        self.assertIn("The conversation was shortened to make room.", [x["text"] for x in self.agent["items"] if x["kind"] == "notice"])

    def test_shortened(self):
        """What is shortened is sent short, not as it once came."""
        long = "x = 1  # " + "a" * 3000
        self.start([think(), run(long, "toolu_1")], [run("print(1)", "toolu_2")], [run("print(2)", "toolu_3")], [say("ok")])
        self.turn()
        self.m.compact(self.agent)
        self.assertEqual(self.turn("more"), "done")
        self.assertNotIn("a" * 2000, json.dumps(self.a.requests[-1]))
        self.assertEqual(self.turn("again"), "done")

    def test_stop_in_the_middle(self):
        def slow(handler):
            handler.send_response(200), handler.end_headers()
            for event in list(self.a.events(self.a.requests[-1], "tool_use", [say("Well"), run("print(1)", "toolu_9")]))[:-4]:
                handler.wfile.write(f"data: {json.dumps(event)}\n\n".encode())
            time.sleep(3)
        self.start(slow)
        self.m.send("go", self.agent)
        while "Well" not in str(self.agent["items"]):
            time.sleep(0.02)
        time.sleep(0.2)
        self.m.stop(self.agent)
        while self.agent["busy"]:
            time.sleep(0.02)
        self.assertEqual(self.turn("go on"), "done")

    def test_resume(self):
        self.start([think(), run("print(1)", "toolu_1")], [say("one")])
        self.turn()
        self.agent = self.m.new_agent(resume=self.agent["id"])
        self.assertEqual(self.turn("and?"), "done")
        self.assertEqual(self.a.requests[-1]["messages"][1]["content"][0]["type"], "thinking")
        self.assertEqual(self.a.dropped, [])

    def test_from_one_provider_to_another_and_back(self):
        self.start([think("mine"), run("print(1)", "toolu_1")], [say("one")], other=[("python", {"code": "print(2)", "note": "n"}), "two", "four"])
        self.turn()
        self.m.set_model("o/gpt")
        self.assertEqual(self.turn("next"), "two")
        self.assertEqual({key for message in self.o.requests[-1]["messages"][:4] for key in message}, {"role", "content", "tool_calls", "tool_call_id"})
        self.assertNotIn("mine", json.dumps(self.o.requests[-1]))
        self.m.set_model("a/claude-a")
        self.assertEqual(self.turn("back"), "done")
        text = json.dumps(self.a.requests[-1])
        self.assertIn("mine", text)
        self.assertNotIn("reasoning_content", text)
        self.assertEqual(self.a.dropped, [])
        self.m.set_model("a/claude-b")
        self.assertEqual(self.turn("the other"), "done")
        self.assertNotIn("mine", json.dumps(self.a.requests[-1]))
        self.m.set_model("o/gpt")
        self.assertEqual(self.turn("last"), "four")
        self.assertIn("reasoning_content", json.dumps(self.o.requests[-1]))  # its own

    def test_subagents(self):
        self.start([think(), run("print(spawn('sub'))", "toolu_1")], [think(), run("print(5)", "toolu_2")], [say("five")], [say("It said five.")])
        self.assertEqual(self.turn(), "It said five.")
        self.assertEqual(self.a.dropped, [])

    def test_an_older_model(self):
        self.start([run("print(1)", "toolu_1")], [say("ok")], old=True, thinking={"type": "disabled"}, max_tokens=1000)
        self.assertEqual(self.turn(), "ok")
        self.assertEqual(self.a.requests[0]["max_tokens"], 1000)

    # ---- chat completions ----

    def test_a_plain_server_gets_what_it_got(self):
        """Not one byte more for a server that sends nothing beside its words."""
        call = lambda id, n: {"index": n, "id": id, "function": {"name": "python", "arguments": json.dumps({"code": f"print({n})", "note": "n"})}}
        self.start(other=[rows({"choices": [{"delta": {"tool_calls": [call("a", 0), call("b", 1)]}}]}), rows({"choices": [{"delta": {"content": "ok"}}]})])
        self.m.set_model("o/gpt")
        self.turn()
        body = self.o.requests[1]
        self.assertEqual(list(body), ["model", "messages", "stream", "stream_options", "tools"])
        self.assertEqual(json.dumps(body["messages"][2]), json.dumps({"role": "assistant", "content": "", "tool_calls": [
            {"id": one, "type": "function", "function": {"name": "python", "arguments": json.dumps({"code": f"print({n})", "note": "n"})}} for n, one in enumerate("ab")]}))
        self.assertNotIn("back", json.dumps(self.agent["messages"]))

    def test_signed_calls(self):
        """As Google sends them: the first of several calls has a signature, also when that comes in a piece of its own; each step has one."""
        sign = lambda text: {"google": {"thought_signature": text}}
        args = lambda n: json.dumps({"code": f"print({n})", "note": "n"})
        part = lambda *calls: {"choices": [{"delta": {"tool_calls": list(calls)}}]}
        self.start(other=[rows(part({"index": 0, "id": "a", "function": {"name": "python", "arguments": args(1)}, "extra_content": sign("A")}), part({"index": 1, "id": "b", "function": {"name": "python", "arguments": args(2)}})),
                          rows(part({"index": 0, "id": "c", "function": {"name": "python", "arguments": ""}}), part({"index": 0, "function": {"arguments": args(3)}}), part({"index": 0, "extra_content": sign("C")})),
                          "ok", "ok", "ok"])
        self.m.set_model("o/gpt")
        self.turn()
        calls = [call for message in self.o.requests[2]["messages"] for call in message.get("tool_calls", [])]
        self.assertEqual([call.get("extra_content") for call in calls], [sign("A"), None, sign("C")])
        self.agent = self.m.new_agent(resume=self.agent["id"])
        self.turn("again")
        self.assertIn('"thought_signature": "A"', json.dumps(self.o.requests[-1]))
        self.m.config({"models": {"o/other": {"base_url": self.o.url, "model": "other", "context": 100000}}})
        self.m.set_model("o/other")
        self.turn("other")
        self.assertNotIn("thought_signature", json.dumps(self.o.requests[-1]))

    def test_reasoning_fields(self):
        """One field goes back, the fullest; its pieces are put together."""
        detail = lambda **more: {"type": "reasoning.text", "index": 0, **more}
        delta = lambda **more: {"choices": [{"delta": more}]}
        end = delta(tool_calls=[{"index": 0, "id": "a", "function": {"name": "python", "arguments": json.dumps({"code": "1", "note": "n"})}}])
        for sent, want in (([delta(reasoning_content="ab"), delta(reasoning_content="c")], {"reasoning_content": "abc"}), ([delta(reasoning="ab"), delta(reasoning="c")], {"reasoning": "abc"}),
                           ([delta(reasoning="ab", reasoning_details=[detail(text="ab", id="r")]), delta(reasoning_details=[detail(text="c", signature=None)]), delta(reasoning_details=[detail(signature="S")]),
                             delta(reasoning_details=[{"type": "reasoning.encrypted", "data": "xyz", "index": 1}])],
                            {"reasoning_details": [detail(text="abc", id="r", signature="S"), {"type": "reasoning.encrypted", "data": "xyz", "index": 1}]})):
            self.start(other=[rows(*sent, end), "ok"])
            self.m.set_model("o/gpt")
            self.turn()
            message = self.o.requests[1]["messages"][2]
            self.assertEqual({key: value for key, value in message.items() if key.startswith("reasoning")}, want)


if __name__ == "__main__":
    unittest.main()
