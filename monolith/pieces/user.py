"""The user's own REPL, the first level: what is typed after "/" runs here as Python. Every function of this file without a
_ in front is there by its name, like all tools and pieces. One with `-> None`, here or a piece, acts on the screen: it runs at
once and leaves no row; one of this file with `-> str` only tells the user something, and the agent does not hear of it. What a parameter has behind its colon lists what it can be given: (name, description, what to type, value)."""
import ast, builtins, difflib, inspect, keyword, os, re, threading, time, types

HELP = """/                     Python, with every tool and part by name: /quit, /undo theme, /x = 5
<CR>                  send the message or run the Python; the agent reads it at its next step
<S-CR>                a new line, also <M-CR> and <C-j>
<Esc>                 let go of what is chosen, stop the work, or close the list
<Up>                  earlier messages, or take back a waiting one
@                     the name of a file
{name}                your variable, in a message; {{name}} is only text
<Tab>, <S-Tab>        choose something in the chat: <Up> and <Down> move, <CR> opens it
<C-o>                 open or close everything
<M-Up>, <M-Down>      from message to message
<S-Up>, <S-Down>      select rows of the chat, <C-c> copies them
<PageUp>, <PageDown>  scroll; <Home> and <End> go to the first and the latest message
<C-z>, <M-z>          undo and redo in the text box
/quit, <C-d>          quit, also <C-c> twice; the chat and your unsent text are saved"""


# ---- the level ----

def _me():
    """The user as plain data, like every agent. What Python falls back on beside the user's own variables holds the parts,
    the tools and the functions of this file; `_` is the last value, also what the agent has answered."""
    if "user" not in m.s:
        m.s["user"] = m.new_agent(show=False)
    space = m.s["user"]["space"]
    space.setdefault("__name__", "__python__")
    space.setdefault("__builtins__", {}).update({**vars(builtins), **{name: m._handle(name) for name in m.s["source"]}, **_own(), "exit": m._handle("quit"), "m": m})
    last = next((x for x in reversed(m.s["agent"]["items"]) if x["kind"] == "text" or x.get("own")), {})
    if last.get("kind") == "text":
        space["_"] = last["text"]
    return m.s["user"]


def _own():
    return {name: fn for name, fn in globals().items() if name[0] != "_" and name != "user" and isinstance(fn, types.FunctionType)}


def _look(name):
    """What the user means by this name, or None."""
    space = _me()["space"]
    found = space[name] if name in space else space["__builtins__"].get(name)
    piece = getattr(found, "piece", None)
    if piece in m.s["source"]:
        m._function(piece)  # it is loaded now, and tells its parameters
    return found if piece is None or piece in m.s["source"] else None


def _calls(name):
    return inspect.isroutine(_look(name))


def _wants(name):
    """The parameters that a call of this name cannot do without."""
    fn = _look(name)
    given = inspect.signature(fn).parameters.values() if isinstance(fn, (types.FunctionType, types.MethodType)) else ()
    return [p for p in given if p.default is p.empty and p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)]


def _choices(name):
    """The function that lists what this one can be given, or None."""
    first = next((p.annotation for p in _wants(name)), None)
    return first if isinstance(first, types.FunctionType) else None


def _signature(name, fn):
    try:
        return f"{name}({', '.join(str(p.replace(annotation=p.empty)) for p in inspect.signature(fn).parameters.values())})"
    except (TypeError, ValueError):
        return name


def _working():
    """Since when something of the user's runs; what is over at once does not count."""
    me = m.s.get("user")
    return me["started"] if me and me["busy"] and time.monotonic() - me["started"] > 0.5 else None


def _wrong(code):
    """Why this cannot run, in one short line, or None. Words after the first one look like a message."""
    why, words = _why(code), re.match(r"\S+ +[^\W\d]", code) and "\n" not in code
    return why if not why or not words or why.startswith("Write it") else re.sub(r" Type / to.*| in line \d+\.$", "", why) + " For a message, put a space in front."


def _why(code):
    name, rest = re.match(r"(\w*)(.*)", code, re.S).groups()
    try:
        broken = ast.parse(code) and None
    except (SyntaxError, ValueError) as error:
        broken = f"Not Python yet: {getattr(error, 'msg', error)}" + (f" in line {error.lineno}." if "\n" in code else ".")
    if name.isidentifier() and not keyword.iskeyword(name) and name not in _me()["space"] and _look(name) is None:
        if not rest or re.fullmatch(r"\(.*\)", rest, re.S) or broken and re.match(r" +\w", rest):
            near = difflib.get_close_matches(name, [row[3] for row in m.piece("menu").names("")], 1)
            return f"There is no {name}. " + (f"Did you mean /{near[0]}?" if near else "Type / to see what there is.")
    elif broken and "\n" not in code and re.match(r" +[^\s=]", rest) and callable(_look(name)):
        return f"Write it as /{name}({m.piece('entry').quoted(rest)})" if _wants(name) else f"/{name} takes nothing after it."
    return broken


def _names():
    """What braces can name: the user's variables, `_`, and the tools."""
    return [*(name for name in _me()["space"] if name[:2] != "__" and name != "m"), *sorted({*m.s["tools"], *m.s["bare"]})]


def _braces(text):
    """[(start, end, code, True for {{…}})] of what counts: files, files[0], d["a"], _.name, if all the names exist. They point, nothing is run."""
    name = r"[^\W\d]\w*(?:\.[^\W\d]\w*|\[(?:-?\d+|'[^'\n]*'|\"[^\"\n]*\"|[^\W\d]\w*)\])*"
    known, found = _names(), re.finditer(r"\{\{(%s)\}\}|\{(%s)\}" % (name, name), text)
    return [(k.start(), k.end(), k[1] or k[2], bool(k[1])) for k in found if all(name in known for name in re.findall(r"(?:^|\[)([^\W\d]\w*)", k[1] or k[2]))]


def _told(code):
    """A value as the model gets it: a short one whole, a long one by its name, a function by its parameters."""
    value = eval(code, _me()["space"])
    text = _signature(code, value) if inspect.isroutine(value) else value if isinstance(value, str) else repr(value)
    long = len(text) > 2000 or isinstance(value, (list, tuple, dict, set)) and len(value) > 50
    return text if not long else f"`user.{code}` (in python; {type(value).__name__}{f' of {len(value)}' if hasattr(value, '__len__') else ''}, begins: {text[:300]} …)"


def _message(e):
    """The message in the box as it was typed; its .sent is what the model gets."""
    whole, sent, at = m.piece("composer").whole, "", 0
    for start, end, code, two in _braces(e["text"]):
        sent, at = sent + whole(e, at, start) + ("{%s}" % code if two else _told(code)), end
    return type("Message", (str,), {"sent": (sent + whole(e, at)).strip("\n")})(whole(e).strip("\n"))


def user(code):
    """Run what the user has typed; returns a line for the user when it could not be done. Only the screen may call this:
    what runs here is the user's own and not asked about."""
    if threading.current_thread() is not threading.main_thread() or getattr(m.s["local"], "item", None):
        raise m.piece("model").fail("Only the user can type here.")
    me, chat = _me(), m.s["agent"]
    name, _, given = code.partition("(")
    fn = _look(name) if given and name not in me["space"] else None
    if isinstance(fn, types.FunctionType) and inspect.signature(fn).return_annotation is None:
        try:
            args = ast.literal_eval(f"[{given.rstrip()[:-1]}]")
        except (ValueError, SyntaxError):
            args = None  # more than a call with plain values: not at once
        try:
            return fn(*args) if args is not None else _start(me, chat, code)
        except Exception as error:
            return str(error).split("\n")[0]
    _start(me, chat, code)


def _start(me, chat, code):
    with m.s["lock"]:
        me.update({} if me["busy"] else {"stop": False, "started": time.monotonic(), "touched": {}, "named": {}}, items=chat["items"], busy=me["busy"] + 1)
    threading.Thread(target=_work, args=(me, chat, code), daemon=True).start()


def _work(me, chat, code):
    try:
        m.attempt(me, "python", {"code": code})
    finally:
        with m.s["lock"]:
            me["busy"] -= 1
            if not chat["busy"]:  # else the agent saves it at its next step
                m.session(chat)
        m.touch()


def _heard(agent, most=4000):
    """What the user ran since the last message, for the agent: the code and what came out, the newest first of all."""
    known, out = agent.setdefault("heard", set()), []
    for it in reversed([x for x in agent["items"] if x.get("own") and not x["running"] and x["n"] not in known]):
        known.add(it["n"])
        fn, asked = _own().get(it["code"].partition("(")[0]), any(c["name"] == "agent" and not c.get("agents") for c in it["calls"])
        if most < 1 or fn and inspect.signature(fn).return_annotation is str or asked and it["code"].startswith("agent("):
            continue
        said = "" if asked else it["output"] if it["ok"] else it["result"] or "stopped"  # what it asked this agent stands there already
        out.append(m.piece("attempt").capped(f"/{it['code']}\n{said}".strip(), max(most, 200)))
        most -= len(out[-1])
    return out and "[from the harness] The user ran this after \"/\", in Python of their own. x there is user.x in yours, the last value is user._:\n\n" + "\n\n".join(out[::-1])


# ---- what can be picked ----

def _models():
    models = m.config()["models"]
    names = [m.piece("config").shown(models, key) for key in models]
    makers = [name.partition("/")[0] for name in names]
    names.sort(key=lambda name: makers.index(name.partition("/")[0]))  # what is of one provider stands together
    return [(name, "In use." * (name == m.s["agent"].get("model")), name, name) for name in names]


def _ways():
    guard = m.piece("guard")
    return [(key, text + ", in use" * (key == guard.until()), key, key) for key, text in guard.UNTIL.items()]


def _chats():
    def ago(when):
        gone = max(0, time.time() - when)
        size, unit = next((x for x in ((86400, "day"), (3600, "hour"), (60, "minute")) if gone >= x[0]), (0, ""))
        return f"{int(gone // size)} {unit}{'s' * (gone >= 2 * size)} ago" if size else "just now"
    chats = [chat for chat in m.sessions() if chat["id"] != m.s["agent"]["id"]]
    return [(f"{n}  {' '.join(str(chat['title'] or 'Untitled').split())}", f"{os.path.basename(str(chat['cwd']))} · {ago(chat['when'])}", str(n), chat["id"])
            for n, chat in enumerate(chats, 1)]


def _parts():
    """The agent's tools, then what was changed, then the rest."""
    some = sorted(m.pieces(), key=lambda part: (not part["made_by_agent"], not part["changed"]))
    return [(part["name"], "Made by the agent. " * part["made_by_agent"] + "Changed. " * (part["changed"] and not part["made_by_agent"]) + part["doc"], part["name"], part["name"]) for part in some]


def _changed():
    """What has an earlier version, the newest first."""
    some = sorted(m.pieces(), key=lambda part: -part["when"])
    return [(part["name"], part["doc"], part["name"], part["name"]) for part in some if (part["version"] > 1 if part["made_by_agent"] else part["changed"])]


# ---- what is there for every day ----

def new() -> None:
    """Start a new chat. This one is saved."""
    _switch(None)


def resume(chat: _chats) -> None:
    """Go back to an earlier chat."""
    if chat not in [row["id"] for row in m.sessions()]:
        raise m.piece("model").fail(f"There is no chat {chat}.")
    _switch(chat)


def model(name: _models) -> str:
    """Choose which model answers."""
    m.set_model(name)
    return f"The model is now {name}."


def yes(how: _ways) -> str:
    """Choose how long your yes counts when the agent asks."""
    said = f"Your yes now counts {m.piece('guard').UNTIL[how]}."
    m.config({"yes": how})
    return said


def tools(name: _parts) -> str:
    """Look at the agent's tools and every other part of Monolith."""
    return m.show(name)


def undo(name: _changed):
    """Restore the previous version of a tool or part."""
    said = m.undo(name)
    return f"The previous version of {name} is back." if "before" in said else said.split(";")[0] + "."


def stop() -> str:
    """End the programs that are still running."""
    said, m.s["ui"]["alive"] = m.stop_programs(), None
    for item in m.s["agent"]["items"] if not m.programs() else ():
        item.update({"running": []} if item["kind"] == "done" else {})  # the chat must not go on saying that they run
    m.s["ui"].pop("drawn", None)
    return "Ended: " + ", ".join(said) if said else "No programs are running."


def help(what=None) -> str:
    """Show the keys, or what a function does."""
    return HELP if what is None else f"{what.__name__}{inspect.signature(what)}\n{inspect.getdoc(what) or ''}"


def _switch(chat):
    """Another chat is wanted: stop the work in this one first, so that nothing goes on unseen."""
    agent = m.s["agent"]
    works = [one for one in (m.s["user"], agent) if one["busy"] and one is not getattr(m.s["local"], "agent", None)]
    with m.s["lock"]:
        waiting, agent["queue"][:] = list(agent["queue"]), []
    for wait in (0, 3):  # both at once; 3 seconds are longer than attempt needs to give up
        for one in works:
            m.stop(one, wait)
    if any(one["busy"] for one in (*works, agent)):
        agent["queue"][:0] = waiting
        raise m.piece("model").fail("The agent is still stopping. Please try again in a moment.")
    if works:
        m.piece("menu").say("The work in the other chat was stopped. /resume goes back to it.")
    m.new_agent(chat)
    m.piece("menu").give_back("\n\n".join(waiting))
