"""Talks to a chat completions server and streams the answer."""
import functools, json, os, queue, re, socket, ssl, sys, threading, time, urllib.error, urllib.request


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
    asked()
    try:
        keys = json.loads((m.s["home"] / "keys.json").read_text())
        return keys if isinstance(keys, dict) else {}
    except (OSError, ValueError):
        return {}


def secret(entry):
    """The key for an entry of "models", or None."""
    return os.environ.get(entry.get("key_env") or "", "") or stored().get(str(entry.get("base_url")).rstrip("/"))


def asked():
    """The agent's code may use the model, but looking at the keys themselves is asked about, as opening their file is."""
    frame = sys._getframe(2)
    while frame.f_globals is globals() and frame.f_code.co_name in ("secret", "settings"):
        frame = frame.f_back
    name = str(frame.f_globals.get("__name__"))
    if getattr(m.s.get("local"), "item", None) and (name == "__python__" or m.is_made(name.removeprefix("piece."))):
        guard = m.piece("guard")
        guard.need(guard.KINDS[1][0], f"The agent wants to {guard.KINDS[1][0]}: {m.s['home'] / 'keys.json'}")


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
        raise fail(f"No model is set up. Run this in a terminal: {m.s['shipped'].parents[1] / 'setup'}{'.cmd' * m.s['windows']}")
    entry = models[key]
    for part in ("base_url", "model"):
        if not entry.get(part):
            raise fail(f'The model "{name}" in config.json has no "{part}".')
    if not str(entry.get("context") or 0).isdigit():
        raise fail(f'The "context" of the model "{name}" in config.json must be a number, such as 128000.')
    key = secret(entry)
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
            headers = m.piece("anthropic").headers(headers) if entry.get("format") == "anthropic" else headers
            request = urllib.request.Request(entry["base_url"].rstrip("/") + "/models" + "?limit=1000" * (entry.get("format") == "anthropic"), headers=headers)
            with urllib.request.build_opener(Line(entry)).open(request, timeout=5) as response:
                rows = json.load(response)["data"]
            for row in rows:
                if row.get("id") == entry["model"]:
                    sizes = [row.get(k) for k in ("context_length", "max_model_len", "context_window", "n_ctx", "max_input_tokens")]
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
        said = str(said).strip().replace(secret(entry) or "\0", "…")[:600]  # some servers repeat the key
        long = error.code != 429 and (error.code == 413 or bool(re.search(  # 429 is a limit for a minute, not for the chat
            r"context.{0,20}(length|window|size)|too long|too many tokens|exceeds? .{0,30}context", said, re.I)))
        size = re.search(r"(?:maximum|max|limit)\D{0,40}(\d{4,})", said)
        if long and size:
            m.s.setdefault("limits", {})[entry["base_url"] + " " + entry["model"]] = int(size[1])
        word, plain = meaning(error.code, said)
        plain += f" For another one, run {m.s['shipped'].parents[1] / 'setup'}{'.cmd' * m.s['windows']}." * (word == "key")
        plain += " Add some where the key is from, or take another model with /model." * (word == "credit")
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
    read = m.piece("anthropic").Reader() if entry.get("format") == "anthropic" else lambda chunk: [chunk]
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
                    for chunk in read(data := json.loads(row[5:])):
                        out.put(chunk)
                    if data.get("type") == "message_stop":
                        return out.put(None)
        out.put(fail("The answer of the model broke off before its end.", passing=True, broken=True))
    except Exception as error:
        out.put(error if isinstance(error, ModelError) else explain(error, entry))


def returned(messages, by):
    """The messages as they are sent. What a model gave beside its words, its reasoning and signatures, goes back unchanged, but only to that model."""
    out = []
    for message in messages:
        if back := message.get("back"):
            message = {key: value for key, value in message.items() if key != "back"}
            if back["by"] == by:
                message.update(back["fields"])
                if back["calls"]:
                    message["tool_calls"] = [{**call, **more} for call, more in zip(message["tool_calls"], back["calls"])]
        out.append(message)
    return out


def gather(kept, delta):
    """Put together what a stream says beside its words, for each field that a provider may use."""
    if delta.get("content_blocks"):
        kept["content_blocks"] = delta["content_blocks"]
    for name in ("reasoning_content", "reasoning"):
        if isinstance(delta.get(name), str) and delta[name]:
            kept[name] = kept.get(name, "") + delta[name]
    for part in delta.get("reasoning_details") or []:
        rows = kept.setdefault("reasoning_details", [])
        last = rows[-1] if rows else {}
        if not rows or any(last.get(key) != part.get(key) for key in ("type", "index")) or last.get("id") and part.get("id") not in (None, last["id"]):
            rows.append(dict(part))
        else:
            last.update({key: (last.get(key) or "") + value if key in ("text", "summary", "data") else value for key, value in part.items() if value is not None})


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
    more = {key: value for key, value in entry.items() if key not in ("base_url", "model", "key_env", "context", "format")}
    by, kept, url = entry["base_url"].rstrip("/") + " " + entry["model"], {}, entry["base_url"].rstrip("/") + "/chat/completions"
    body = {**more, "model": entry["model"], "messages": returned(messages, by), "stream": True, "stream_options": {"include_usage": True}}
    if tools:
        body["tools"] = tools
    if entry.get("format") == "anthropic":
        url, headers, body = m.anthropic(entry, headers, body)
    request = urllib.request.Request(url, json.dumps(body).encode(), headers)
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
                raise fail(f"The model server reported: {str(said).replace(secret(entry) or chr(0), '…')}", "context" in str(said))
            usage = chunk.get("usage") or usage
            for choice in chunk.get("choices") or []:
                finish = choice.get("finish_reason") or finish
                delta = choice.get("delta") or choice.get("message") or {}
                gather(kept, delta)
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
                    if part.get("extra_content"):  # Google signs its calls there
                        call["extra_content"] = {**call.get("extra_content", {}), **part["extra_content"]}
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
    message, signed = {"role": "assistant", "content": text}, [{"extra_content": call.pop("extra_content")} if "extra_content" in call else {} for call in calls]
    if calls and not agent["stop"]:
        message.update(tool_calls=calls, cut=finish == "length")
    elif calls:  # they will not run, so nothing may go back that names them
        signed, kept["content_blocks"] = [], []
    fields = next(({name: kept[name]} for name in ("content_blocks", "reasoning_details", "reasoning_content", "reasoning") if kept.get(name)), {})  # they say the same
    if fields or any(signed):
        message["back"] = {"by": by, "fields": fields, "calls": signed if any(signed) else []}
    if show:
        size = (usage or {}).get("total_tokens") or len(json.dumps(messages)) // 4
        agent["percent"] = min(100, round(100 * size / limit(agent)))
        m.touch()
    return message
