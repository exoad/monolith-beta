"""A scriptable chat completions server on localhost, for tests only."""
import http.server, json, threading


def rows(*chunks, end="data: [DONE]\n\n"):
    """A step that sends these chunks as they are, and then the line is cut."""
    def answer(handler):
        handler.wfile.write(b"HTTP/1.0 200 OK\r\n\r\n" + ("".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + end).encode())
    return answer


class FakeServer:
    """steps: a text, a (tool, arguments) pair, ("cut" or "length", text) for an answer that breaks
    off, a dict that is sent as an error 400, or a function that gets the handler and answers itself."""

    def __init__(self, *steps):
        self.steps, self.requests, fake = list(steps), [], self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                fake.requests.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                step = fake.steps.pop(0) if fake.steps else "done"
                if callable(step):
                    return step(self)
                kind = step[0] if isinstance(step, tuple) and step[0] in ("cut", "length") else ""
                step = step[1] if kind else step
                if isinstance(step, dict):
                    return self.answer(step.get("code", 400), json.dumps(step))
                deltas = [{"reasoning_content": "hmm"}]
                if isinstance(step, str):
                    deltas += [{"content": step[:3]}, {"content": step[3:]}]
                else:
                    text = json.dumps(step[1])
                    deltas += [{"tool_calls": [{"index": 0, "id": f"c{len(fake.requests)}",
                                                "function": {"name": step[0], "arguments": text[:9]}}]},
                               {"tool_calls": [{"index": 0, "function": {"arguments": text[9:]}}]}]
                rows = [{"choices": [{"delta": d}]} for d in deltas] + [{"choices": [], "usage": {"total_tokens": 50}}]
                if kind == "length":
                    rows[-2]["choices"][0]["finish_reason"] = "length"
                self.answer(200, "".join(f"data: {json.dumps(r)}\n\n" for r in rows)
                            + "data: [DONE]\n\n" * (kind != "cut"))

            def answer(self, code, text):
                self.send_response(code)
                self.send_header("Content-Length", str(len(text.encode())))
                self.end_headers()
                self.wfile.write(text.encode())

            def log_message(self, *args):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/v1"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
