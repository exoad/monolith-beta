"""Sees what running code does to files and which programs it starts, whatever way it does it."""
import atexit, difflib, functools, os, stat, subprocess, sys, tempfile, threading, time
import importlib._bootstrap_external as importer

LIMIT = 1_000_000
PROGRAMS = {"subprocess.Popen", "os.system", "os.exec", "os.posix_spawn"}
FILES = {"os.remove", "os.rmdir", "os.rename", "os.truncate", "os.mkdir", "shutil.rmtree", "shutil.move", "shutil.copyfile"}
WRAPPERS = {("piece.watch", "owned"), ("piece.watch", "begun"), ("piece.watch", "system"), ("piece.watch", "copied")}  # they stand around the agent's own calls


def changes(old, new, around=2):
    """A line diff: added, deleted, and rows of [line number, sign, text]."""
    a, b, rows, add, gone = old.splitlines(), new.splitlines(), [], 0, 0
    for group in difflib.SequenceMatcher(None, a, b, autojunk=len(a) > 2000).get_grouped_opcodes(around):
        for tag, i1, i2, j1, j2 in group:
            if tag == "equal":
                rows += [[j1 + k + 1, " ", b[j1 + k]] for k in range(j2 - j1)]
                continue
            rows += [[i + 1, "-", a[i]] for i in range(i1, i2)] + [[j + 1, "+", b[j]] for j in range(j1, j2)]
            gone, add = gone + i2 - i1, add + j2 - j1
    return {"add": add, "del": gone, "rows": rows[:2000]}


def text_of(path):
    """The text of a small regular file, "" if there is none yet, None for anything else."""
    try:
        info = os.stat(path)
        if not stat.S_ISREG(info.st_mode) or info.st_size > LIMIT:
            return None
        with open(path, encoding="utf-8", newline="") as file:
            return file.read()
    except FileNotFoundError:
        return ""
    except (OSError, ValueError):
        return None


def stamp(path):
    """What tells one state of a file from another; None when nothing is there."""
    try:
        info = os.lstat(path)
    except OSError:
        return None
    return info.st_size, info.st_mtime_ns, info.st_ino


def remember(paths):
    """The files and folders that a command names, as they are before it runs; not what this turn made itself."""
    agent = getattr(m.s["local"], "agent", None) or m.s["agent"]
    began = time.time() - (time.monotonic() - agent["started"])
    for full in sorted(filter(None, paths))[:50]:
        full = os.path.join(os.path.realpath(os.path.dirname(full)), os.path.basename(full))
        if full in agent["named"] or full in agent["touched"]:
            continue
        was = stamp(full)
        if was and getattr(os.lstat(full), "st_birthtime", 0) >= began:
            was = None
        shown = os.path.relpath(full, agent["cwd"]) if m.piece("guard").within(full, os.path.realpath(agent["cwd"])) else full
        agent["named"][full] = shown, text_of(full) if was else "", was


def own_folder():
    """A temporary folder for this program alone; everything the agent starts uses it too."""
    above = os.path.realpath(tempfile.gettempdir())
    if os.path.basename(above).startswith("monolith-"):
        above = os.path.dirname(above)
    folder = tempfile.mkdtemp(prefix="monolith-", dir=above)
    tempfile.tempdir = os.environ["TMPDIR"] = os.environ["TEMP"] = os.environ["TMP"] = m.s["temp"] = folder

    def leave():
        try:
            os.rmdir(folder)
        except OSError:
            pass  # something is left in it; the system clears old temporary files
    atexit.register(leave)


def follow(local):
    """A thread that the agent's code starts belongs to the same try, unless it is the turn of another agent. A program
    gets a session of its own, so that it cannot read the keys or write on the screen."""
    start, begin = threading.Thread.start, subprocess.Popen.__init__

    @functools.wraps(start)
    def started(thread):
        if getattr(local, "item", None) is not None and getattr(getattr(thread, "_target", None), "piece", "") != "turn":
            run, agent, item = thread.run, local.agent, local.item

            def owned():
                local.agent, local.item, local.call = agent, item, None
                try:
                    run()
                except m.piece("attempt").Stopped:
                    pass
            thread.run = owned
        return start(thread)

    @functools.wraps(begin)
    def begun(process, *args, **kwargs):
        own = getattr(local, "item", None) is not None and not {"preexec_fn", "process_group"} & set(kwargs)
        if own:
            kwargs = {**m.piece("programs").APART, **{name: value for name, value in kwargs.items() if value is not None}}
        begin(process, *args, **kwargs)
        if own and kwargs.get("start_new_session", True):
            local.agent.setdefault("groups", set()).add(process.pid)
            m.piece("programs").follow(process, str((*args, kwargs.get("args"))[0]))

    shell = os.system

    def system(command):  # os.system itself would leave it the terminal, as for a password
        if getattr(local, "item", None) is None:
            return shell(command)
        code = subprocess.call(command, shell=True)
        return code << 8 if code >= 0 else -code
    threading.Thread.start, subprocess.Popen.__init__, os.system = started, begun, system
    if m.s["windows"]:
        import _winapi
        copy = getattr(_winapi, "CopyFile2", None)

        def copied(source, target, *more):  # from Python 3.12 on shutil.copy2 uses it, and it tells no hook
            sys.audit("shutil.copyfile", source, target), sys.audit("open", target, "w", 0)
            return copy(source, target, *more)
        if copy:
            _winapi.CopyFile2 = copied


def mine():
    """The try that this thread works for, or None. A thread that is left of an earlier one, as in a pool that was kept,
    goes over to the one that runs now."""
    local = m.s["local"]
    item = getattr(local, "item", None)
    if item is not None and not item.get("running", True) and not item.get("halted"):
        now = next((x for x in reversed(local.agent["items"]) if x.get("running") is True and not x.get("writing") and x.get("own") == item.get("own")), item)
        if now is not item:
            item = local.item = now
            local.call = None
    return item


def install():
    """One hook for the process; what it does is looked up in this piece every time."""
    if m.s.get("hooked"):
        return
    m.s["hooked"], local = True, m.s["local"]
    own_folder()
    follow(local)
    for name in ("ask", "attempt", "circle", "config", "guard", "programs", "kept", "make", "model", "record"):
        m._function(name)  # loaded now, so that the hook does not load them in the middle of other code
    events = {"open", "compile", *FILES, *PROGRAMS}

    def hook(event, args):
        if event not in events or getattr(local, "busy", False) or m.piece("watch").mine() is None:
            return
        local.busy, local.item["outside"] = True, local.item.get("outside", 0) + (event != "compile")
        try:
            if event == "compile":
                m.piece("make").heard(*args[:2])
            elif not m.piece("watch").internal(sys._getframe(1)):
                m.watch(event, args)
        except Exception as error:
            if hasattr(error, "words") or event in PROGRAMS or event in FILES:
                raise
        finally:
            local.busy = False
    sys.addaudithook(hook)


def caching(frame):
    """True if an import does this to keep the bytecode of the module it has just compiled. The whole way from the
    importer must be there, so that code which calls one of these functions itself is still judged."""
    if frame.f_code is importer._write_atomic.__code__:
        frame = frame.f_back
    for made in (importer.SourceFileLoader.set_data, importer.SourceFileLoader._cache_bytecode,
                 importer.SourceLoader.get_code):
        if frame is None or frame.f_code is not made.__code__:
            return False
        frame = frame.f_back
    return True


def internal(frame):
    """True if a part of the program itself does this, such as m.define writing to the store, and not the agent's
    code or a tool. The nearest frame that is not a library decides."""
    if caching(frame):
        return True
    while frame:
        space = frame.f_globals
        name = space.get("__name__") or ("piece.loader" if space.get("m") is m else "")
        if name == "__python__":
            return False
        if name.startswith("piece.") and (name, frame.f_code.co_name) not in WRAPPERS:
            return name[6:] in m.s["base"] and not m.is_tool(name[6:])
        frame = frame.f_back
    return False


def watch(event, args):
    """Ask before risky programs and files; remember the text of a file before it is opened for writing."""
    local = m.s["local"]
    if local.item.get("halted"):
        raise m.piece("attempt").Stopped
    if event in PROGRAMS:
        command = args[0] if event == "os.system" else args[1]
        command = os.fsdecode(command) if isinstance(command, (str, bytes)) else " ".join(
            os.fsdecode(part) for part in command or [])
        if reader := m.guard(command, event, args):
            m.piece("kept").program(reader)
        if not local.call:
            command = m.piece("powershell").told(command) if m.s["windows"] else command.removeprefix("/bin/sh -c ")
            local.item["calls"].append(m.piece("record").started("run", m.piece("attempt").written("run", [command], {})))
            m.touch()
        return
    if not isinstance(args[0], (str, bytes, os.PathLike)):
        return
    shown = os.fsdecode(args[0])
    if shown == "/dev/tty" or m.s["windows"] and shown.upper() in ("CON", "CONIN$", "CONOUT$"):
        error = OSError("The terminal belongs to the screen. Pass what is needed as an argument, or ask().")
        error.words = "no terminal"
        raise error
    if event == "open":
        mode, flags = args[1], args[2]
        writes = set(mode) & set("wax+") if isinstance(mode, str) else (flags or 0) & (os.O_WRONLY | os.O_RDWR)
        m.guard(shown, event if writes else "read", args)
        if not writes:
            return
        m.piece("kept").python(event, args)
    else:
        m.piece("kept").python(event, args)
        if event == "shutil.copyfile":
            return  # it opens its target next
        m.guard("", event, args)
        if event != "os.rename":
            return
        shown = os.fsdecode(args[1])
    full, owner, seen = os.path.realpath(shown), local.call or local.item, local.agent.setdefault("seen", {})
    if event == "os.rename" and not os.path.lexists(full) and not full.startswith(os.path.realpath(m.s["home"]) + os.sep):
        if full not in local.agent["named"]:
            local.agent["touched"][full] = local.agent["touched"].get(full) or (shown, "", None)  # it only gets another name
        local.agent.setdefault("wrote", set()).add(full)
        return
    if not full.startswith(os.path.realpath(m.s["home"]) + os.sep) and (id(owner), full) not in seen:
        seen[id(owner), full] = shown, text_of(full), stamp(full)


def settle(owner):
    """Put the changes of files on the call or the try that made them."""
    local = m.s["local"]
    seen = local.agent.setdefault("seen", {})
    for key in [k for k in list(seen) if k[0] == id(owner)]:
        shown, old, was = seen.pop(key)
        new = text_of(key[1]) if os.path.exists(key[1]) else None
        if None in (old, new) and os.path.isfile(key[1]) and stamp(key[1]) != was:  # not a text
            local.agent["touched"].setdefault(key[1], (shown, old, was))
        if old is None or new is None or old == new:
            continue
        local.agent["touched"].setdefault(key[1], (shown, old, was))
        local.agent.setdefault("wrote", set()).add(key[1])
        diff = {"path": shown, **changes(old, new)}
        said = f"+{diff['add']} -{diff['del']}"
        if owner is local.item or owner["diff"]:
            local.item["calls"].append(m.piece("record").started("changed", m.piece("attempt").written("changed", [shown], {}), result=said, diff=diff))
        else:
            owner.update(diff=diff, result=owner["result"] or said)


def files(agent):
    """Every file changed, replaced, renamed or deleted in this turn, from its first state to its last; not the temporary ones."""
    out, temp, home = [], os.path.realpath(m.s.get("temp") or "/dev/null") + os.sep, os.path.realpath(agent["cwd"])
    every = {**agent["named"], **agent["touched"]}
    every = {full: (os.path.relpath(full, home) if m.piece("guard").within(full, home) else shown, old, was)
             for full, (shown, old, was) in every.items() if not full.startswith(temp)}
    gone = [full for full, (_, _, was) in every.items() if was and not os.path.lexists(full)]
    states = {full: stamp(full) for full in every if os.path.isfile(full)}
    first = {was: full for full, (_, _, was) in every.items() if was}
    moved = {first[now]: full for full, now in states.items() if first.get(now, full) != full}  # where each file is now: the same file
    for full in states:  # or the same text
        source = next((g for g in gone if g not in moved and every[g][1] and every[g][1] == text_of(full)), None)
        moved |= {source: full} if source and not every[full][2] and full not in moved.values() else {}
    for full, (shown, old, was) in every.items():
        if full in moved:
            out.append({"path": every[moved[full]][0], "from": shown, "word": "renamed", "add": 0, "del": 0, "rows": []})
        elif full in gone and not any(full.startswith(other + os.sep) for other in gone):
            out.append({"path": shown, "word": "deleted", **changes(old or "", "")})
        if full in moved.values() and (full in moved or not was) or not os.path.isfile(full) or stamp(full) == was:
            continue
        new = text_of(full)
        if None in (old, new):  # not a text
            out.append({"path": shown, "word": "replaced" if was else "new", "add": 0, "del": 0, "rows": []})
        elif new != old:
            out.append({"path": shown, **changes(old, new)})
    return out
