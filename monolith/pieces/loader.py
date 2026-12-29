"""Finds, runs, changes and undoes every piece, itself included."""
import builtins, functools, linecache, os, re, sys, threading, time
from importlib.machinery import SourceFileLoader
from pathlib import Path


class Refused(Exception):
    """A change that was not made; the message says why."""
    expected = True


class Piece:
    """m.piece(NAME).x: the other names in a piece, always the current ones."""

    def __init__(self, m, name):
        self.__dict__.update(m=m, name=name)

    def __getattr__(self, attr):
        try:
            return self.m.s["live"][self.name][attr]
        except KeyError:
            old = self.m._changed(self.name) and re.search(rf"^(def |class )?{attr}\b", self.m.s["base"].get(self.name) or "", re.M)
            raise AttributeError(f"piece {self.name} has no {attr}" + f". Your own {self.name} does not fit this version of Mono: mono --safe starts without it, "
                                 f"mono remove {self.name} takes the new one." * bool(old)) from None


class Rows(list):
    """A list of dicts that prints as one short line for each: its first two values."""

    def __repr__(self):
        return "\n".join(" ".join(": ".join(map(str, [*row.values()][:2])).split())[:120] for row in self) or "[]"


class Live(dict):
    """{name: the names inside that piece}. A shipped piece runs when it is first asked for: what is not used costs nothing.
    No lock: the audit hook may be the first to ask."""

    def __init__(self, m):
        self.m = m

    def __missing__(self, name):
        s = self.m.s
        if name not in s["source"]:
            raise KeyError(name)
        space = self.setdefault(name, self.m._build(name, s["source"][name], self.m._shipped(name)))
        self.m._handle(name)
        return space


class Monolith:
    def __getattr__(self, name):
        if name.startswith("__") or name == "s":
            raise AttributeError(name)
        self._function(name)
        call = self.__dict__[name] = self._handle(name)
        return call

    def _handle(self, name):
        """The function that m.NAME is: it always runs the current version, and looks like it to inspect and help."""
        handles = self.s.setdefault("handles", {})
        if name not in handles:
            def call(*args, **kwargs):
                return self._call(name, args, kwargs)
            call.__name__ = call.__qualname__ = name
            handles[name] = call
        if name in self.s["live"]:  # it has run
            functools.update_wrapper(handles[name], self._function(name))
        handles[name].piece = name
        return handles[name]

    def _function(self, name):
        try:
            return self.s["live"][name][name]
        except KeyError:
            raise AttributeError(f"there is no piece named {name!r}; m.pieces() lists them") from None

    def _shipped(self, name):
        """The file of a shipped piece. On Windows those in windows/ stand in for the ones of the same name."""
        own = self.s["windows"] and self.s["shipped"].with_name("windows") / (name + ".py")
        return own if own and own.exists() else self.s["shipped"] / (name + ".py")

    def _stored(self, name):
        return self.s["home"] / "pieces" / (name + ".py")

    def _changed(self, name):
        return self.s["source"].get(name) != self.s["base"].get(name)

    def checking(self):
        """True only in the separate process that tries a change."""
        return sys.orig_argv[-1] == "--selfcheck"

    def is_made(self, name):
        """True for a tool the agent made."""
        return name in self.s["source"] and name not in self.s["base"]

    def is_tool(self, name):
        """True for what the agent's code calls by its bare name."""
        return name in self.s["bare"]

    def piece(self, name):
        """The names inside a piece: m.piece("sh").x"""
        return Piece(self, name)

    def pieces(self):
        """Every piece: name, doc, changed, made_by_agent, version."""
        out = Rows()
        for name in sorted(self.s["source"]):
            docs = [self._function(name).__doc__, self.s["live"][name].get("__doc__")]
            doc = next(filter(None, docs if self.is_tool(name) else docs[::-1]), "").strip()
            out.append({"name": name, "doc": doc.split("\n")[0], "changed": self._changed(name) or self._stored(name).exists(),
                        "made_by_agent": self.is_made(name), "version": len(self.history(name)) + 1,
                        "when": self._stored(name).stat().st_mtime if self._stored(name).exists() else 0})
        return out

    def show(self, name):
        """The current source of a piece."""
        if name not in self.s["source"]:
            raise Refused(f"there is no piece named {name!r}; for files there are read, write and replace")
        return self.s["source"][name]

    def history(self, name):
        """Files with the earlier versions of a piece, oldest first."""
        return sorted((self.s["home"] / "history" / name).glob("[0-9]*.py"))

    def _call(self, name, args, kwargs):
        fn, ran = self._function(name), self.s.get("ran", 0)
        if name in self.s["bare"]:
            if getattr(self.s["local"], "item", None) is None:
                return fn(*args, **kwargs)
            return self.record(name, fn, args, kwargs)
        try:
            return fn(*args, **kwargs)
        except (Exception, SystemExit) as error:
            trace, files = error.__traceback__, []
            while trace:
                files.append(trace.tb_frame.f_code.co_filename)
                trace = trace.tb_next
            own = any(file.startswith("<python") for file in files)  # the agent's code failed, not the piece that ran it
            if len(files) == 1:  # the arguments did not fit: that is the fault of whoever called
                caller = sys._getframe(2).f_globals.get("__name__") or ""
                own = caller == "__python__" or self.is_tool(caller.removeprefix("piece."))
            same = name in self.s["source"] and self._function(name) is fn
            if getattr(error, "expected", False) or own or not same or not self._changed(name) \
                    or self.checking() or self.s["quit"]:
                raise
            self._undo(name)
            self._notice(f"The changed {name} failed ({type(error).__name__}: {error}). "
                         "The version before it is back.", True)
            if self.s.get("ran", 0) > ran:  # the agent's code has run in it, and must not run twice
                error.expected = True
                raise
        return self._call(name, args, kwargs)

    def _notice(self, text, error=False):
        agent = getattr(self.s["local"], "agent", None) or self.s.get("agent")
        if agent is None:
            if (text, error) not in self.s["pending"]:  # several versions may fail in the same way
                self.s["pending"].append((text, error))
            return
        agent["notes"].append(text)
        self.touch({"kind": "notice", "text": text, "error": error}, agent)

    def _build(self, name, source, path=None):
        space = {"m": self, "__name__": "piece." + name}
        for other in self.s["bare"] if name not in self.s["base"] else ():
            if other != "m" and not hasattr(builtins, other):
                space[other] = self._handle(other)
        if path and path == self._shipped(name) and path.read_text() == source:  # else an update came while this runs
            code = SourceFileLoader(name, str(path)).get_code(name)  # compiled once, then kept in __pycache__
        else:
            code = compile(source, str(path or f"<piece {name}>"), "exec")
        exec(code, space)
        if not callable(space.get(name)) or hasattr(space[name], "piece"):
            raise Refused(f"the code must define {name}(...)")
        return space

    def _live(self, name, source, space):
        if name == "loader":
            space["loader"](self)
        self.s["live"][name], self.s["source"][name] = space, source
        file = f"<piece {name}>"
        linecache.cache[file] = (len(source), None, source.splitlines(True), file)
        self._handle(name)
        self._listed()

    def _listed(self):
        """What follows from the sources: m.s["tools"], the agent's tools; "bare", all that its code calls by name; "changed",
        the shipped pieces that are not as shipped. "edits" tells the screen that rows drawn before may look different now."""
        base, source = self.s["base"], self.s["source"]
        self.s["tools"] = sorted(set(source) - set(base))
        self.s["bare"] = {name for name in source if name not in base or "\nTOOL = True\n" in source[name]}
        self.s["changed"] = [name for name in base if self._changed(name)]
        self.s["edits"] += 1
        self.s["version"] += 1

    def _write(self, path, text):
        """Replace a file of the store in one step; several programs may do that at the same time."""
        path.parent.mkdir(parents=True, exist_ok=True)
        new = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.new")
        new.write_text(text)
        for wait in (0.05, 0.3, 1, 0) if self.s["windows"] else (0,):  # there it fails while another program reads the file
            try:
                return new.replace(path)
            except PermissionError:
                if not wait:
                    raise
                time.sleep(wait)

    def _store(self, name, source):
        path, own = self._stored(name), (None, source, self.s["base"].get(name), self.s["seen"].get(name))
        other = path.read_text() if path.exists() else None
        if other not in own:  # written by another running program, or not loaded because of --safe or a mistake in it
            self._keep(name, other)
        if source is None or source == self.s["base"].get(name):
            path.unlink(missing_ok=True)
        else:
            self._write(path, source)
        self.s["seen"][name] = source

    def _keep(self, name, source, kind=""):
        """Nothing is ever overwritten: 0001.py is an earlier version, undone-0001.py one that was taken back."""
        folder = self.s["home"] / "history" / name
        folder.mkdir(parents=True, exist_ok=True)
        last = max([int(p.stem.rpartition("-")[2]) for p in folder.glob(kind + "[0-9]*.py")], default=0)
        (folder / f"{kind}{last + 1:04d}.py").write_text(source)

    def _selfcheck(self, name=None, source=None):
        """Runs a whole small session, with the candidate if there is one, in a separate process and home."""
        import shutil, subprocess, tempfile
        with tempfile.TemporaryDirectory() as folder:
            pieces = Path(folder) / "pieces"
            pieces.mkdir()
            for path in (self.s["home"] / "pieces").glob("*.py"):
                if path.stem not in self.s["skipped"]:
                    shutil.copy(path, pieces)
            if name:
                (pieces / (name + ".py")).write_text(source)
            says = f"{name} was not changed: the self-check" if name else "The self-check"
            env = {**os.environ, "MONOLITH_HOME": folder, "PYTHONDONTWRITEBYTECODE": "1",
                   "PYTHONPATH": str(self.s["shipped"].parent.parent)}
            try:
                done = subprocess.run([sys.executable, "-m", "monolith", "--selfcheck"], cwd=folder, env=env,
                                      stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
            except subprocess.TimeoutExpired:
                raise Refused(f"{says} did not end in 60 seconds") from None
            if done.returncode:
                said = (done.stdout + done.stderr).strip()
                why = said.splitlines()[-1][:300] if said else "no reason given"
                raise Refused(f"{says} failed: {why}\n{said[-1500:]}")
            return done.stdout

    def define(self, name, source):
        """Make or replace a piece. It is tested first, then live at once."""
        if not re.fullmatch(r"[A-Za-z_]\w*", name):
            raise Refused(f"{name!r} is not a usable name")
        if name not in self.s["base"] and (name == "m" or hasattr(builtins, name)):
            raise Refused(f"{name} is a name of Python itself, choose another one")
        if name == "s" or hasattr(type(self), name):
            raise Refused(f"m.{name} belongs to the loader; change it with m.edit('loader', old, new)")
        try:
            space = self._build(name, source)
            check = getattr(space.get("check"), "__code__", None)
            if check and check.co_varnames[:check.co_argcount] == ("m",):
                space["check"](self)
            if name not in self.s["base"]:
                import inspect
                inspect.signature(space[name])  # annotations are read late, and the list of tools needs them
        except Refused:
            raise
        except Exception as error:
            where = f" (line {error.lineno})" if isinstance(error, SyntaxError) else ""
            raise Refused(f"{name} was not changed: {type(error).__name__}: {error}{where}") from None
        if name in ("guard", "watch", "ask", "answer", "selfcheck") and getattr(self.s["local"], "item", None) and not self.checking():
            what = "the part that tests every change before it goes live" if name == "selfcheck" else "a part that decides what you are asked about"
            self.piece("guard").need("change " + name, f"Change {name}, {what}?")
        if name in self.s["base"] and not self.checking():
            self._selfcheck(name, source)
        with self.s["lock"]:
            old = self.s["source"].get(name)
            if old == source:
                return f"{name} is unchanged"
            self._live(name, source, space)
            if old is not None:
                self._keep(name, old)
            self._store(name, source)
        agent = getattr(self.s["local"], "agent", None) or self.s["agent"]
        if name in self.s["base"] and agent and not self.checking():  # for the user only; the agent knows it
            self.touch({"kind": "notice", "text": f"Monolith changed: {name}. /undo {name} takes it back.",
                        "error": False}, agent)
        return f"{name} is live" + (f"; the old one is back with m.undo({name!r})" if old is not None else "")

    def edit(self, name, old, new, *more):
        """Replace one exact passage in a piece's source; further pairs of old, new go live with it as one change."""
        source, texts = self.show(name), (old, new, *more)
        if len(texts) % 2:
            raise Refused(f"{name} was not changed: the last old text has no new one")
        for old, new in zip(texts[::2], texts[1::2]):
            if source.count(old) != 1:
                raise Refused(f"the text to replace occurs {source.count(old)} times in {name}, it must be once"
                              + f": {old[:60]!r}. Nothing was changed" * bool(more))
            source = source.replace(old, new)
        return self.define(name, source)

    def undo(self, name):
        """Go back to the version before."""
        return self._undo(name)

    def _undo(self, name):
        with self.s["lock"]:
            stored, versions = self._stored(name), self.history(name)
            unused = stored.exists() and stored.read_text() != self.s["source"].get(name)
            if name not in self.s["source"] and not versions and not unused:
                raise Refused(f"there is no piece named {name!r}")
            source = versions[-1].read_text() if versions else self.s["base"].get(name)
            if source == self.s["source"].get(name) and not unused:
                return f"{name} has no earlier version"
            if source is None and name not in self.s["skipped"]:
                return f"{name} has no earlier version; m.remove({name!r}) removes it"
            gone = stored.read_text() if unused else self.s["source"].get(name)
            if gone is not None:
                self._keep(name, gone, "undone-")
            if source is None:
                self._drop(name)
                return f"{name} is removed, it had no earlier version"
            self._live(name, source, self._build(name, source))
            self.s["seen"][name] = stored.read_text() if stored.exists() else None
            self._store(name, source)
            if versions:
                versions[-1].unlink()
            return f"{name} is back to the version before"

    def _drop(self, name):
        self.s["live"].pop(name, None), self.s["source"].pop(name, None), self.__dict__.pop(name, None)
        self._store(name, None)
        self._listed()

    def remove(self, name):
        """Remove a tool you made, or return a shipped piece to its original."""
        with self.s["lock"]:
            source, base = self.show(name), self.s["base"].get(name)
            if source != base:
                self._keep(name, source)
            if base is None:
                self._drop(name)
                return f"{name} is removed; m.undo({name!r}) brings it back"
            self._live(name, base, self._build(name, base))
            self._store(name, base)
            return f"{name} is the shipped one again"


def private_terminal(s):
    """Keep a private copy of the terminal; in screen mode nothing else can reach it."""
    def failed(*error):
        import traceback
        os.write(s["tty_out"], "".join(traceback.format_exception(*error)).encode())
    s["screen"] = not {"run", "pieces", "undo", "remove", "restore", "--selfcheck", "--help", "-h"} & set(sys.argv[1:])
    if "MONOLITH_NOTE" in os.environ:  # mono.sh waits for this program
        s["note"] = int(os.environ.pop("MONOLITH_NOTE"))
        os.set_inheritable(s["note"], False)
    s["tty_in"], s["tty_out"] = os.dup(0), os.dup(1)
    s["log"] = s["home"] / "output.log" if s["screen"] else None
    sys.excepthook = failed
    null = os.open(os.devnull, os.O_RDONLY)
    os.dup2(null, 0), os.close(null)
    if s["screen"]:
        try:
            s["home"].mkdir(parents=True, exist_ok=True)
            log = os.open(s["log"], os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_APPEND, 0o600)
        except OSError as error:
            sys.exit(f"Monolith cannot write to its folder {s['home']}: {error.strerror}")
        os.dup2(log, 1), os.dup2(log, 2), os.close(log)


def loader(m):
    """Puts the current loader in charge of m, and at the start loads every piece."""
    s = m.s
    if sys.version_info < (3, 11):
        sys.exit("Monolith needs Python 3.11 or newer.")
    if "live" in s:
        for name in [n for n in m.__dict__ if n != "s"]:
            del m.__dict__[name]
        m.__class__ = Monolith
        return
    s.setdefault("windows", os.name == "nt")
    private_terminal(s)
    s.update(live=Live(m), source={}, base={}, seen={}, skipped={}, bare=set(), tools=[], pending=[], version=0, edits=0, count=0,
             lock=threading.RLock(), local=threading.local(), agent=None, quit=False)
    m.__class__ = Monolith
    try:
        load_all(m, s)
    except Exception:
        os.dup2(s["tty_in"], 0), os.dup2(s["tty_out"], 1), os.dup2(s["tty_out"], 2)
        raise


def load_all(m, s):
    """The sources of all shipped pieces; then the changed ones and the agent's tools from the store, which run at once."""
    for path in [*sorted(s["shipped"].glob("*.py")), *(s["shipped"].with_name("windows").glob("*.py") if s["windows"] else ())]:
        source = path.read_text()
        if "\nOPTIONAL = True" not in source or (s["home"] / path.stem).exists():  # an extra that the user chose in setup
            s["base"][path.stem] = s["source"][path.stem] = s["seen"][path.stem] = source
    stored = {p.stem: p for p in sorted((s["home"] / "pieces").glob("*.py"))}
    if "--safe" in sys.argv:
        off, tools = sorted(set(stored) & set(s["base"])), len(set(stored) - set(s["base"]))
        if stored:
            s["pending"].append(("Safe mode. Not used now: " + ", ".join(
                [f"the changed {name}" for name in off] + [f"{tools} tool{'s' * (tools != 1)}"] * bool(tools))
                + "." + (f" /undo {off[0]} takes a change back for good." if off else ""), False))
        stored = {}
    m._listed()
    s["bare"] |= set(stored) - set(s["base"])  # a tool may use one that is loaded after it
    for name, path in stored.items():
        try:
            if name == "loader" and str(path) != loader.__code__.co_filename:
                raise RuntimeError("it failed at the start; m.undo('loader') removes it")
            source = path.read_text()
            s["live"][name], s["seen"][name] = m._build(name, source, path), source
            s["source"][name] = source
            m._handle(name)
        except Exception as error:
            s["skipped"][name] = f"{type(error).__name__}: {error}"
            s["pending"].append((f"The stored {name} was skipped ({s['skipped'][name]}).", True))
    m._listed()
    hidden = [path for name, path in stored.items() if name in s["base"] and s["screen"] and path.stat().st_mtime < m._shipped(name).stat().st_mtime]
    if hidden:  # an update brought a newer one; told once, since the own one counts as newer from then on
        names = [path.stem for path in hidden]
        s["pending"].append((f"Your own {', '.join(names)} hide{'s' * (len(names) == 1)} what an update has brought. /m.remove(\"{names[0]}\") takes the new one.", False))
        [os.utime(path) for path in hidden]
    [s["live"][name] for name in s["base"] if "\nOPTIONAL = True" in s["base"][name]]  # extras run at once, like the stored ones
