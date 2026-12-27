"""Talks to a chat completions server and streams the answer."""
import functools, json, os, queue, re, socket, ssl, threading, time, urllib.error, urllib.request


class ModelError(Exception):
    expected = True
    too_long = passing = broken = False
    word, wait = "", None  # what it is, as meaning() says it; the seconds that the server asks to wait


def fail(text, too_long=False, passing=False, broken=False):
    """passing: it may work in a moment. broken: the answer had begun."""
    error = ModelError(text)
    error.too_long, error.passing, error.broken = too_long, passing, broken
    return error


def stored():
    """The keys that `setup` keeps, {address: key}. The guard asks before anything else reads that file."""
    try:
        keys = json.loads((m.s["home"] / "keys.json").read_text())
        return keys if isinstance(keys, dict) else {}
    except (OSError, ValueError):
        return {}


def settings(agent):
    config, path = m.config(), m.s["home"] / "config.json"
    name, models = agent["model"] or config["model"], config["models"]
    if not isinstance(models, dict) or not all(isinstance(entry, dict) for entry in models.values()):
        raise fail(f'"models" in {path} must look like {{"NAME": {{"base_url": ..., "model": ...}}}}.')
    names = m.piece("config")
    key = names.named(models, name)
    if name and models and not key:
        raise fail(f"There is no model {name!r} in {path}. There are: {', '.join(names.shown(models, one) for one in models)}.")
    if not key:
        raise fail(f"No model is set up. Run this in a terminal: {m.s['shipped'].parents[1] / 'setup'}")
    entry = models[key]
    for part in ("base_url", "model"):
        if not entry.get(part):
            raise fail(f'The model "{name}" in config.json has no "{part}".')
    if not str(entry.get("context") or 0).isdigit():
        raise fail(f'The "context" of the model "{name}" in config.json must be a number, such as 128000.')
    key = os.environ.get(entry.get("key_env") or "", "") or stored().get(entry["base_url"].rstrip("/"))
    if entry.get("key_env") and not key:
        raise fail(f"The key for {name} is missing: set the environment variable {entry['key_env']}.")
    headers = {"Content-Type": "application/json", "User-Agent": "monolith"}
    if key:
        headers["Authorization"] = "Bearer " + key
    return entry, headers


def limit(agent):
    """The context size: from the settings, else from the server, else a guess."""
    entry, headers = settings(agent)
    known, key = m.s.setdefault("limits", {}), entry["base_url"] + " " + entry["model"]
    if key not in known and entry.get("context"):
        known[key] = int(entry["context"])
    if key not in known:
        known[key] = 128000
        try:
            request = urllib.request.Request(entry["base_url"].rstrip("/") + "/models", headers=headers)
            with urllib.request.build_opener(Line(entry)).open(request, timeout=5) as response:
                rows = json.load(response)["data"]
            for row in rows:
                if row.get("id") == entry["model"]:
                    sizes = [row.get(k) for k in ("context_length", "max_model_len", "context_window", "n_ctx")]
                    known[key] = next((int(size) for size in sizes if size), known[key])
        except Exception:
            pass
    return known[key]


def meaning(code, said):
    """(word, sentence) for the refusals that a user can do something about; `setup` uses it too."""
    if code == 402 or re.search(r"\bcredits?\b|billing|balance|insufficient_quota|current quota|spending limit", said, re.I):
        return "credit", "The account of this key has no credit left."
    bad = r"incorrect|invalid|not valid|wrong|unknown"
    if code in (400, 401, 403) and re.search(r"\bkey\b.{0,40}\b(expired|disabled|revoked|blocked|inactive)|\b(expired|disabled|revoked|blocked)\b.{0,20}\bkey\b", said, re.I):
        return "key", "This key has expired or is switched off."
    if code == 401 or code in (400, 403) and re.search(rf"\b({bad})\b.{{0,20}}api.?key|api.?key.{{0,20}}\b({bad})\b", said, re.I):
        return "key", "This key is not accepted."
    return ("busy", "Too many requests for the moment.") if code == 429 else ("", "")


def explain(error, entry):
    """An error of the connection or the server as one clear sentence."""
    if isinstance(error, urllib.error.HTTPError):
        said = ""
        try:
            with error:
                said = error.read().decode("utf-8", "replace")
            data = json.loads(said)
            data = data.get("error", data)
            said = data.get("message", data) if isinstance(data, dict) else data
        except Exception:  # not JSON, or this broke off too
            pass
        said = str(said).strip()[:600]
        long = error.code != 429 and (error.code == 413 or bool(re.search(  # 429 is a limit for a minute, not for the chat
            r"context.{0,20}(length|window|size)|too long|too many tokens|exceeds? .{0,30}context", said, re.I)))
        size = re.search(r"(?:maximum|max|limit)\D{0,40}(\d{4,})", said)
        if long and size:
            m.s.setdefault("limits", {})[entry["base_url"] + " " + entry["model"]] = int(size[1])
        word, plain = meaning(error.code, said)
        plain += f" For another one, run {m.s['shipped'].parents[1] / 'setup'}." * (word == "key")
        problem = fail(f"{plain} The model server answered {error.code}: {said or error.reason}".strip(), long,
                       not long and word != "credit" and (error.code in (408, 429) or error.code >= 500))
        after = str((error.headers or {}).get("Retry-After") or "")
        problem.word, problem.wait = word, float(after) if re.fullmatch(r"\d+(\.\d+)?", after) else None
        return problem
    if isinstance(error, urllib.error.URLError):
        problem = fail(f"The model server at {entry['base_url']} cannot be reached: {error.reason}", passing=True)
        problem.word = "unreachable"
        return problem
    return fail(f"The answer of the model broke off: {type(error).__name__}: {error}", passing=True, broken=True)


def cap(agent):
    """How many characters of an output go to the model: about a tenth of its context, at most 12000."""
    try:
        return max(2000, min(12000, limit(agent) * 4 // 10))
    except Exception:  # no model is set up
        return 12000


@functools.cache
def trust(secure):
    """The certificates of the system, read once and only for https: that takes time and some megabytes, which urllib would
    spend on every request."""
    context = ssl.create_default_context() if secure else ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.set_alpn_protocols(["http/1.1"])
    return context


class Line(urllib.request.HTTPSHandler, urllib.request.HTTPHandler):
    """Keeps the socket, so that stopping can hang up: a small server goes on reading the prompt until then."""
    sock = None

    def __init__(self, entry):
        super().__init__(context=trust(entry["base_url"].startswith("https:")))

    def do_open(self, kind, request, **more):
        def made(*args, **kwargs):
            link = kind(*args, **kwargs)
            connect = link.connect
            link.connect = lambda: (connect(), setattr(self, "sock", link.sock))
            return link
        return super().do_open(made, request, **more)

    def hang_up(self):
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except (AttributeError, OSError):
            pass  # not connected yet, or not any more


def read_stream(request, entry, out, stopped, line):
    """Runs in its own thread, so that stopping never waits for the network."""
    try:
        with urllib.request.build_opener(line).open(request, timeout=600) as response:
            for row in response:
                if stopped.is_set():
                    return
                row = row.decode("utf-8", "replace").strip()
                if row.startswith("{"):  # a server that does not stream
                    out.put(json.loads(row))
                if row.startswith("{") or row.startswith("data:") and row[5:].strip() == "[DONE]":
                    return out.put(None)
                if row.startswith("data:"):
                    out.put(json.loads(row[5:]))
        out.put(fail("The answer of the model broke off before its end.", passing=True, broken=True))
    except Exception as error:
        out.put(explain(error, entry))


class Shown:
    """The text or thought that is being streamed to the screen."""

    def __init__(self, agent, show):
        self.agent, self.show, self.item, self.begun = agent, show, None, 0

    def add(self, kind, piece):
        if not self.show:
            return
        if self.item is None or self.item["kind"] != kind:
            if not piece.strip():
                return
            self.close()
            self.begun = time.monotonic()
            self.item = m.touch({"kind": kind, "text": "", "done": False, "seconds": 0}, self.agent)
        self.item["text"] += piece
        m.touch()

    def close(self):
        if self.item:
            self.item.update(done=True, seconds=time.monotonic() - self.begun)
            m.touch()
        self.item = None


def model(agent, messages, tools=None, show=True):
    """Send the messages, stream text and thoughts to the screen, return the assistant's message; "cut" in it: the last call is not whole."""
    entry, headers = settings(agent)
    more = {key: value for key, value in entry.items() if key not in ("base_url", "model", "key_env", "context")}
    body = {**more, "model": entry["model"], "messages": messages, "stream": True, "stream_options": {"include_usage": True}}
    if tools:
        body["tools"] = tools
    request = urllib.request.Request(entry["base_url"].rstrip("/") + "/chat/completions",
                                     json.dumps(body).encode(), headers)
    out, stopped, line = queue.Queue(), threading.Event(), Line(entry)
    threading.Thread(target=read_stream, args=(request, entry, out, stopped, line), daemon=True).start()
    text, calls, at, usage, finish, shown = "", [], {}, None, None, Shown(agent, show)
    try:
        while not agent["stop"]:
            try:
                chunk = out.get(timeout=0.1)
            except queue.Empty:
                continue
            if chunk is None:
                break
            if isinstance(chunk, Exception):
                if getattr(chunk, "broken", False) and (finish or text and not calls):
                    finish = finish or "broken"  # with a finish only the last line is missing, as some servers do it
                    break
                raise chunk
            if chunk.get("error"):
                said = chunk["error"].get("message", "") if isinstance(chunk["error"], dict) else chunk["error"]
                raise fail(f"The model server reported: {said}", "context" in str(said))
            usage = chunk.get("usage") or usage
            for choice in chunk.get("choices") or []:
                finish = choice.get("finish_reason") or finish
                delta = choice.get("delta") or choice.get("message") or {}
                thought = delta.get("reasoning_content") or delta.get("reasoning")
                if isinstance(thought, str) and thought:
                    shown.add("thought", thought)
                if delta.get("content"):
                    text += delta["content"]
                    shown.add("text", delta["content"])
                for part in delta.get("tool_calls") or []:
                    index, function = part.get("index", len(calls)), part.get("function") or {}
                    call = at.get(index)
                    if not call or function.get("name") and part.get("id") not in (None, "", call["id"]):
                        call = at[index] = {"id": "", "type": "function", "function": {"name": "", "arguments": ""}}
                        calls.append(call)  # some servers give every call the same index
                    call["id"] = part.get("id") or call["id"] or f"call_{time.time_ns()}"
                    call["function"]["name"] = function.get("name") or call["function"]["name"]
                    sent = function.get("arguments") or ""
                    call["function"]["arguments"] += sent if isinstance(sent, str) else json.dumps(sent)
                if calls and show:
                    shown.close()
                    m.writing(agent, calls)
    except BaseException:
        m.writing(agent)
        raise
    finally:
        stopped.set()
        line.hang_up()
        shown.close()
    if agent["stop"]:
        m.writing(agent)
    if finish in ("length", "broken") and show and not calls and not agent["stop"]:
        why = "it reached the length limit of the model" if finish == "length" else "the connection broke off"
        m.touch({"kind": "notice", "text": f"This answer is cut off: {why}.", "error": True}, agent)
        agent["notes"].append(f"Your last answer was cut off: {why}.")
        agent["failed"] = True
    message = {"role": "assistant", "content": text}
    if calls and not agent["stop"]:
        message.update(tool_calls=calls, cut=finish == "length")
    if show:
        size = (usage or {}).get("total_tokens") or len(json.dumps(messages)) // 4
        agent["percent"] = min(100, round(100 * size / limit(agent)))
        m.touch()
    return message
