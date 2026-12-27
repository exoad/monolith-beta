"""One call of the model, run as one try: started, watched, stopped, and described for the screen."""
import ctypes, inspect, io, json, linecache, os, signal, sys, threading, time, traceback

LIMIT = 12000


class Stopped(BaseException):
    """Raised inside running code when the user stops the turn."""


class Endless(BaseException):
    """Raised inside code that only computes, for longer than it may."""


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
        item["shape"] = m.shape(value)
        if value is not None:
            print(value if isinstance(value, str) else repr(value))
        item["ok"], item["result"] = m.outcome(value, item)
    except Endless:
        item["result"] = "stopped, it did not come to an end"
        print(item["stuck"])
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
            print("".join(traceback.format_exception(type(error), error, trace)))
            name = os.path.basename(str(getattr(error, "filename", ""))).removesuffix(".py")
            if isinstance(error, FileNotFoundError) and m.is_made(name):
                print(f"The code of your tool {name} is m.show({name!r}).")
        item["result"] = getattr(error, "words", None) or m.piece("outcome").plain(f"{type(error).__name__}: {error}")
    m.piece("watch").settle(item)
    m.piece("kept").tell()


class Patience:
    """Ends python code that computes for a minute without printing, opening a file or starting a program: a loop that never ends.
    Waiting costs nothing. How long: "patience" in config.json, or m.s["patience"] = SECONDS before the code; 0 is for ever."""

    def __init__(self, item, thread):
        self.item, self.thread, self.next, self.sign, self.begun = item, thread, time.monotonic() + 1, None, 0.0
        self.most = m.s["patience"] if "patience" in m.s else m.config().get("patience", 60)

    def look(self):
        if not self.most or time.monotonic() < self.next:
            return
        self.next, sign = time.monotonic() + 1, (self.item.get("outside", 0), self.item.get("lines", 0), len(self.item["output"]))
        used = m.piece("programs").busy(self.thread) or 0.0
        if sign != self.sign:
            self.sign, self.begun = sign, used
        frame = sys._current_frames().get(self.thread.ident)
        while frame and not frame.f_code.co_filename.startswith(("<python", "<piece", str(m.s["home"]))):
            frame = frame.f_back
        if used - self.begun < self.most or not frame:
            return
        self.begun = used - self.most + 5  # code that catches it is asked again
        file, line = frame.f_code.co_filename, frame.f_lineno
        self.item["stuck"] = (f"Stopped after {self.most:g} seconds of computing without any sign from outside, so this loop probably never ends. "
                              f"It stood in {frame.f_code.co_name}, line {line}: {linecache.getline(file, line).strip()}\n"
                              f"If it really takes that long: m.s['patience'] = 600 (seconds) first, or print something now and then.")
        ctypes.pythonapi.PyThreadState_SetAsyncExc(ctypes.c_ulong(self.thread.ident), ctypes.py_object(Endless))


def interrupt(agent, thread, hard):
    """Raise Stopped in the running code and end its commands."""
    ctypes.pythonapi.PyThreadState_SetAsyncExc(ctypes.c_ulong(thread.ident), ctypes.py_object(Stopped))
    sign = signal.SIGKILL if hard else signal.SIGTERM
    for process in list(agent["procs"]):
        try:
            os.killpg(process.pid, sign)
        except OSError:
            pass
    for pid, _ in m.piece("programs").table():
        if pid not in m.s.get("left", ()):
            try:
                os.kill(pid, sign)
            except OSError:
                pass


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
    fn = m._function(name)
    if "note" not in inspect.signature(fn).parameters:
        item["note"] = str(wanted.pop("note", ""))
    args, kwargs = fitted(fn, wanted)
    item.update(tool=name, made=m.is_made(name), event="used" if m.is_made(name) else "ran", source=m.show(name),
                version=len(m.history(name)) + 1, call=written(name, args, kwargs),
                signature=f"{name}({', '.join(inspect.signature(fn).parameters)})")
    if item["made"]:
        item["use"] = m.piece("proof").use(name, args, kwargs)
    return lambda: fn(*args, **kwargs)


class Meter:
    """The most memory that a try took: of its largest program, or of this program itself if nothing else ran in it."""

    def __init__(self, item):
        self.item, self.programs, self.next = item, m.piece("programs"), time.monotonic() + 1
        self.first = self.most = self.programs.resident()
        with m.s["lock"]:
            self.others = m.s.setdefault("meters", [])
            self.alone = not self.others
            for other in self.others:
                other.alone = False
            self.others.append(self)

    def look(self):
        self.most = max(self.most or 0, self.programs.resident() or 0)
        if time.monotonic() < self.next:
            return
        size, self.next = self.programs.largest(), time.monotonic() + 1
        for one in [self.item, *[call for call in self.item["calls"] if call["running"]][-1:]] if size else []:
            one["memory"] = max(one.get("memory") or 0, size)
        m.touch()

    def end(self):
        self.look()
        with m.s["lock"]:
            self.others.remove(self)
        sizes = [call["memory"] for call in self.item["calls"] if call.get("memory")]
        grown = self.most - self.first if self.first and self.alone else 0
        if grown >= 2 ** 20:  # less than that may be anything
            sizes.append(grown)
        self.item["memory"] = max([*sizes, self.item["memory"] or 0]) or None


def blank(agent):
    """A try of which nothing is known yet."""
    return {"kind": "try", "tool": "python", "made": False, "event": "ran", "version": 0, "call": "", "note": "",
            "code": "", "change": None, "ok": False, "running": True, "started": time.monotonic(), "seconds": 0,
            "result": "", "memory": None, "output": "", "latest": "", "calls": [], "id": f"<python {agent['id']} {agent['tries']}>"}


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
    item = m.piece("attempt").blank(agent)
    run = prepare(agent, name, wanted, item, why)
    linecache.cache[item["id"]] = (len(item["code"]), None, item["code"].splitlines(True), item["id"])
    m.writing(agent, item=item)
    m.s["ran"] = m.s.get("ran", 0) + 1
    since = os.path.getsize(m.s["log"]) if m.s["log"] else 0
    meter = m.piece("attempt").Meter(item)
    thread = threading.Thread(target=work, args=(agent, item, run), daemon=True)
    thread.start()
    asked, seen, patience = 0, since, m.piece("attempt").Patience(item, thread)
    while thread.is_alive():
        thread.join(0.05)
        if m.s["log"] and (size := os.path.getsize(m.s["log"])) != seen:  # a program that writes straight to the terminal
            seen, item["tail"] = size, m.tail(logged(max(since, size - 8000)))
            m.touch()
        meter.look(), patience.look()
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
    if m.s["log"]:
        text = logged(since)
        item["output"], item["lines"] = item["output"] + text, item.get("lines", 0) + text.count("\n")
    item["output"] = capped(item["output"]).rstrip()
    item.pop("tail", None)
    item.update(running=False, seconds=time.monotonic() - item["started"])
    m.touch()
    meter.end()
    if "use" in item:
        m.piece("proof").ended(item.pop("use"), item["ok"], item["result"], agent)
    return capped(item["output"], m.piece("model").cap(agent)) or ("(done, no output)" if item["ok"] else item["result"] or "failed")
