"""One call of the model, run as one try: started, watched, stopped, and described for the screen."""
import io, json, linecache, os, sys, threading, time

LIMIT = 12000


class Stopped(BaseException):
    """Raised inside running code when the user stops the turn."""


class Endless(BaseException):
    """Raised inside code that only computes, in `mono run`, where nobody can press <Esc>."""
    words = "stopped, it did not come to an end"

    def __str__(self):
        return "it computed for very long without any sign from outside. If it really takes that long, print something now and then."


def capped(text, limit=LIMIT):
    if len(text) <= limit:
        return text
    return f"{text[:limit // 2]}\n... {len(text) - limit} characters left out ...\n{text[-(limit // 2):]}"


class Router(io.TextIOBase):
    """Stands in for sys.stdout and sys.stderr: a try gets its own output, the rest passes on."""

    def __init__(self, real):
        self.real = real

    def write(self, text):
        item = m.piece("watch").mine()
        if item is None:
            self.real.write(text), self.real.flush()
        else:
            item["lines"] = item.get("lines", 0) + str(text).count("\n")
            item["output"] = capped(item["output"] + str(text), 4 * LIMIT)
            item["tail"] = None  # the newest is in the output
            m.touch()
        return len(text)

    def writable(self):
        return True

    def flush(self):
        self.real.flush()

    def fileno(self):
        return self.real.fileno()


def written(name, args, kwargs):
    """A call as short normal Python: download_song("4:25")."""
    def one(value):
        text = json.dumps(value, ensure_ascii=False) if isinstance(value, str) else repr(value)
        return text if len(text) <= 300 else text[:200] + "…" + text[-60:]
    return f"{name}({', '.join([one(a) for a in args] + [f'{k}={one(v)}' for k, v in kwargs.items()])})"


def fitted(fn, wanted):
    """The model's arguments in the order and the simple types that the function asks for."""
    import inspect
    args, kwargs, plain = [], dict(wanted), True
    for key, parameter in inspect.signature(fn).parameters.items():
        if key not in kwargs or parameter.kind is not parameter.POSITIONAL_OR_KEYWORD:
            plain = False
            continue
        for real in (int, float):
            if isinstance(kwargs[key], str) and (parameter.annotation in (real, real.__name__)
                                                 or type(parameter.default) is real):
                try:
                    kwargs[key] = real(kwargs[key])
                except ValueError:
                    pass
        if plain and parameter.default is parameter.empty:
            args.append(kwargs.pop(key))
        else:
            plain = False
    return args, kwargs


def work(agent, item, run):
    """Runs in a thread of its own, so that it can be stopped."""
    local = m.s["local"]
    local.agent, local.item, local.call = agent, item, None
    try:
        value = run()
        if value is not None:
            print(value if isinstance(value, str) else repr(value))
        item["ok"], item["result"] = m.outcome(value, item)
    except Stopped:
        item["result"] = "stopped"
        print("Stopped by the user.")
    except BaseException as error:
        trace = error.__traceback__
        while trace and not trace.tb_frame.f_code.co_filename.startswith(("<python", "<piece", str(m.s["home"]))):
            trace = trace.tb_next
        if getattr(error, "expected", False):
            print(error)
        else:
            import traceback
            print("".join(traceback.format_exception(type(error), error, trace)))
            name = os.path.basename(str(getattr(error, "filename", ""))).removesuffix(".py")
            if isinstance(error, FileNotFoundError) and m.is_made(name):
                print(f"The code of your tool {name} is m.show({name!r}).")
        plain = m.piece("outcome").plain if not item.get("own") else lambda text: text.split("\n")[0]
        item["result"] = getattr(error, "words", None) or plain(f"{type(error).__name__}: {error}")
    while m.s["lock"]._is_owned():  # Python 3.14 can stop code between taking the lock and the `with` that gives it back
        m.s["lock"].release()
    m.piece("watch").settle(item)
    m.piece("kept").tell()


def endless(item, thread, before, most):
    """End code that computes for `most` seconds without printing, opening a file or starting a program; waiting costs nothing.
    before: what it had done when it was last seen to do something, and the processor time then."""
    did, used = (item.get("outside", 0), item.get("lines", 0), len(item["output"])), time.process_time()
    if did != before[0]:
        return did, used
    if used - before[1] < most:
        return before
    throw(thread, Endless)
    return did, used - most + 5  # code that catches it is asked again


def starting(thread):
    """True while its code starts another thread or the turn of an agent."""
    frame = sys._current_frames().get(thread.ident)
    while frame and (frame.f_globals.get("__name__"), frame.f_code.co_name) not in (("threading", "start"), ("piece.send", "send")):
        frame = frame.f_back
    return frame is not None


def throw(thread, error):
    """Raise it there, but not halfway through a start: that turn would count as busy for good, and Python 3.11 may give the
    error to the new thread instead, for which the old one then waits without end."""
    import ctypes
    ident, what, until = ctypes.c_ulong(thread.ident), ctypes.py_object(error), time.monotonic() + 0.5
    while starting(thread) and time.monotonic() < until:
        time.sleep(0.001)
    ctypes.pythonapi.PyThreadState_SetAsyncExc(ident, what)


def interrupt(agent, thread, hard):
    """Raise Stopped in the running code and end its commands."""
    throw(thread, Stopped)
    own = m.piece("programs")
    for process in list(agent["procs"]):
        own.end(process.pid, hard, True)
    for pid, _ in own.table():
        if pid not in m.s.get("left", ()) and own.users(pid) == (agent is m.s.get("user")):
            own.end(pid, hard)


def logged(since):
    """What subprocesses wrote on the redirected descriptors since then."""
    try:
        with open(m.s["log"], "rb") as file:
            file.seek(since)
            return file.read().decode("utf-8", "replace")
    except OSError:
        return ""


def prepare(agent, name, wanted, item, why=""):
    """Fill in what the try is, and return the function that does it."""
    if name in ("make", "python"):
        item["note"], item["code"] = str(wanted.get("note", "")), str(wanted.get("code", ""))
    elif not m.is_tool(name):
        why = f"There is no tool {name!r}. There are: " + ", ".join(["make", "python", *m.s["tools"]])
    if why:
        item.update(call=name + "(…)", code="", source=item["code"])  # it can be opened, but did not run

        def refused():
            raise m.piece("model").fail(why)
        return refused
    if name == "make":
        tool = str(wanted.get("name", ""))
        item.update(tool=tool, made=True, event="improved" if m.is_made(tool) else "made", call=tool + "(…)")
        return lambda: m.make(tool, item["note"])
    if name == "python":
        return lambda: m.python(item["code"], item)
    import inspect
    fn = m._function(name)
    if "note" not in inspect.signature(fn).parameters:
        item["note"] = str(wanted.pop("note", ""))
    args, kwargs = fitted(fn, wanted)
    item.update(tool=name, made=m.is_made(name), event="used" if m.is_made(name) else "ran", source=m.show(name),
                version=len(m.history(name)) + 1, call=written(name, args, kwargs),
                signature=f"{name}({', '.join(inspect.signature(fn).parameters)})")
    return lambda: fn(*args, **kwargs)


def blank(agent):
    """A try of which nothing is known yet."""
    return {"kind": "try", "tool": "python", "made": False, "event": "ran", "version": 0, "call": "", "note": "",
            "code": "", "change": None, "ok": False, "running": True, "started": time.monotonic(), "seconds": 0,
            "result": "", "output": "", "latest": "", "calls": [], "id": f"<python {agent['id']} {agent['tries']}>"}


def told(name, wanted):
    """What a call says about itself, without running it."""
    if name == "python":
        return {"note": str(wanted.get("note", "")), "code": str(wanted.get("code", ""))}
    return {"tool": name, "event": "used", "call": written(name, (), {k: v for k, v in wanted.items() if k != "note"})}


def attempt(agent, name, wanted, why=""):
    """Run python, make or a tool as one try, or show why it may not run; returns the text for the model."""
    if "stdout" not in m.s:
        m.s["stdout"], m.s["stderr"] = sys.stdout, sys.stderr
        sys.stdout, sys.stderr = Router(sys.stdout), Router(sys.stderr)
    m.piece("watch").install()
    if m.piece("guard").until() == "once":
        m.s["agent"]["allowed"].clear()
    agent["tries"] += 1
    item, own = m.piece("attempt").blank(agent), agent is m.s.get("user")
    item.update({"own": True} if own else {})
    run = prepare(agent, name, wanted, item, why)
    linecache.cache[item["id"]] = (len(item["code"]), None, item["code"].splitlines(True), item["id"])
    m.writing(agent, item=item)
    m.s["ran"] = m.s.get("ran", 0) + 1
    log = m.s["log"] if not (own and m.s["agent"]["busy"]) else None  # it is the agent's programs that write there
    since = os.path.getsize(log) if log else 0
    thread = threading.Thread(target=work, args=(agent, item, run), daemon=True)
    thread.start()
    asked, seen, did, patience = 0, since, (None, 0), 0 if m.s["screen"] else m.config().get("patience", 60)
    while thread.is_alive():
        thread.join(0.05)
        if log and (size := os.path.getsize(log)) != seen:  # a program that writes straight to the terminal
            seen, item["tail"] = size, m.tail(logged(max(since, size - 8000)))
            m.touch()
        if patience:
            did = endless(item, thread, did, patience)
        if agent["stop"] and thread.is_alive():
            asked += 1
            if asked % 8 == 1:
                item["halted"] = asked > 8  # a moment to clean up, then no program and no file any more
                interrupt(agent, thread, asked > 8)
            if asked > 30:
                item["output"] += "\nStopped by the user, and left behind because it did not end."
                break
    if agent["stop"]:
        item["halted"] = True  # for what is left of it: threads, and code that did not end
        item["result"] = item["result"] or "stopped"  # also when it had not begun
    if log:
        text = logged(since)
        item["output"], item["lines"] = item["output"] + text, item.get("lines", 0) + text.count("\n")
    item["output"] = capped(item["output"]).rstrip()
    item.pop("tail", None)
    item.update(running=False, seconds=time.monotonic() - item["started"])
    if own:
        after = next((i for i, x in enumerate(agent["items"]) if x is item), 0) + 1
        item["below"] = item["output"].strip() in [str(x.get("text")).strip() for x in agent["items"][after:]]  # the answer it asked for stands there
    m.touch()
    return capped(item["output"], m.piece("model").cap(agent)) or ("(done, no output)" if item["ok"] else item["result"] or "failed")
