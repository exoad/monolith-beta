"""Keeps a function that ran in python as a tool, together with all that it needs. Nothing is typed again."""
import ast, builtins, dis, importlib.util, inspect, os, re, sys, textwrap, types
from pathlib import Path

FIXED = {"calendar", "collections", "dataclasses", "datetime", "decimal", "enum", "fractions", "functools", "itertools", "math",
         "operator", "pathlib", "re", "statistics", "string", "struct", "types", "typing", "zoneinfo"}
OUTSIDE = {"open", "input", "print", "eval", "exec", "globals", "locals", "vars", "now", "today", "utcnow", "cwd", "home", "exists",
           "read_text", "read_bytes", "iterdir", "glob", "rglob", "stat"}  # calls whose value belongs to a moment or a folder


class NotMade(Exception):
    expected = True


def note(ran, text, nodes):
    """Remember how each name came about: {name: the source of its statement}, or None if no single statement says it."""
    defs = ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Import, ast.ImportFrom
    for node in nodes:
        if isinstance(node, defs[3:]):
            for alias in node.names:
                name = alias.asname or alias.name.partition(".")[0]
                line = ast.unparse(ast.ImportFrom(node.module, [alias], node.level) if isinstance(node, ast.ImportFrom) else ast.Import([alias]))
                old = ran.get(name) or ""  # import urllib.request, then import urllib.parse
                ran[name] = f"{old}\n{line}" if old.startswith("import ") and "." in line and line not in old else line
        elif isinstance(node, defs):
            first = min([node.lineno, *(d.lineno for d in node.decorator_list)])
            ran[node.name] = textwrap.dedent("\n".join(text.split("\n")[first - 1:node.end_lineno]))
        else:
            source = ast.get_source_segment(text, node) if isinstance(node, (ast.Assign, ast.AnnAssign)) else None
            ran.update({n.id: source for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)})
            for part in ("orelse", "handlers", "body"):  # what the body says counts more
                inner = getattr(node, part, None)
                for one in inner if isinstance(inner, list) else []:
                    if isinstance(one, defs) or not isinstance(node, (ast.For, ast.While)):
                        note(ran, text, one.body if part == "handlers" else [one])


def heard(text, file):
    """Code that the agent's code runs with exec counts too. This is called in the audit hook."""
    text = text.decode("utf-8", "replace") if isinstance(text, bytes) else text
    if isinstance(text, str) and "def " in text and not re.match(r"<(python|piece|tool|unknown)|/", str(file)):
        try:
            note(m.s["local"].agent["ran"], text, ast.parse(text).body)
        except SyntaxError:
            pass


def table(text):
    """The same for a whole text, such as a script."""
    ran = {}
    note(ran, text, ast.parse(text).body)
    return ran


def outer(source):
    """The names that source takes from outside itself."""
    used, todo, top = set(), [compile(source, "<tool>", "exec")], set()
    while todo:
        code = todo.pop()
        does = [(i.opname, i.argval) for i in dis.get_instructions(code)]
        own = {name for op, name in does if op == "STORE_NAME"}
        top = top or own
        used |= {name for op, name in does if op == "LOAD_GLOBAL" or op == "LOAD_NAME" and name not in own}
        todo += [c for c in code.co_consts if isinstance(c, types.CodeType)]
    return sorted(n for n in used - top if not hasattr(builtins, n) and not n.startswith("__"))


def lasting(source, ran):
    """True for a statement that gives the same in every chat: a function, an import, a value that is written down here."""
    node = ast.parse(source).body[0]
    if not isinstance(node, (ast.Assign, ast.AnnAssign)):
        return True
    inside = {n.arg for n in ast.walk(node) if isinstance(n, ast.arg)} | {n.id for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
    for call in (n for n in ast.walk(node) if isinstance(n, ast.Call)):
        root, last = call.func, getattr(call.func, "attr", getattr(call.func, "id", ""))
        while isinstance(root, ast.Attribute):
            root = root.value
        if last in OUTSIDE:
            return False
        if isinstance(root, ast.Name) and root.id not in inside and not hasattr(builtins, root.id):
            said = ran.get(root.id) or "def "  # a tool, or read and sh
            taken = re.match(r"(?:from|import) (\w+)", said)
            if taken and taken[1] not in FIXED or said.startswith(("def ", "async ", "@")):
                return False
    return True


def gather(name, ran, folder, done, bad):
    """Put the source of name into done, after everything that it needs. bad: {name: why it cannot be kept}."""
    source = ran.get(name)
    if name in done or name in bad or name == "m" or name not in ran and m.is_tool(name):
        return
    script = re.match(r"(from|import) (\w+)(?: import (\w+)$)?", source or "")
    if script and os.path.isfile(path := os.path.join(folder, script[2] + ".py")):  # its own script may be gone next time
        if script[3] != name:
            bad[name] = f"comes from {script[2]}.py in this folder"
            return
        with open(path, encoding="utf-8") as file:
            return gather(name, table(file.read()), folder, done, bad)
    if name not in ran and (name in sys.stdlib_module_names or importlib.util.find_spec(name)):
        source = f"import {name}"
    elif name not in ran:
        bad[name] = "is not defined"
        return
    elif source is None or not lasting(source, ran):
        bad[name] = "holds data of this chat"
        return
    bad[name] = ""  # while it is looked at: two functions may need each other
    for other in outer(source):
        gather(other, ran, folder, done, bad)
    del bad[name]
    done[name] = source


def find(name, agent):
    """What ran under this name with the names around it: in python, else in a script that the agent wrote. None: nothing new did, or m.edit has kept it."""
    for path in [None, *sorted((p for p in agent.get("wrote", ()) if p.endswith(".py") and os.path.exists(p)), key=os.path.getmtime, reverse=True)]:
        try:
            ran = table(Path(path).read_text("utf-8")) if path else agent["ran"]
        except (SyntaxError, UnicodeDecodeError):
            continue
        same = re.match(rf"{name} = (\w+)$", ran.get(name) or "")  # another name for it
        if re.match(rf"(async )?def |@|from \w+ import {name}$", ran.get(same[1] if same else name) or ""):
            return ran
    if m.is_made(name):
        return None
    ran = agent["ran"]
    others = [n for n, said in ran.items() if (said or "").startswith("def ")]
    whole = [n for n in others if n not in {used for other in others for used in outer(ran[other])}
             and re.search(r"\b(open|read|write|sh|http|Path|listdir|glob|urlopen)\b", ran[n])]
    if len(whole) == 1:
        ran[name] = f"{name} = {whole[0]}"  # the one function that does the work goes by another name
        return ran
    first = re.sub(r"_?(v?\d+|new|fixed|better|improved)$", "", name)
    if first != name and m.is_made(first):  # typing all of it again would leave two tools for one job
        raise NotMade(f"There is {first} already, and nothing named {name} ran in this chat. Do not make a second tool: change {first} with "
                      f"m.edit({first!r}, old, new) in python, that keeps it at once.")
    raise NotMade(f"No function {name} ran in this chat. " + (f"These did: {', '.join(others[-8:])}. To keep one of them under this name, run {name} = {others[-1]} in python; "
                                                                 "else put" if others else "Put") + f" the whole work into def {name}(...) in python and run it. Then call make.")


def path_in(source, agent):
    """A file or folder of this one job that is written into the code, or None."""
    tree, home = ast.parse(source), os.path.realpath(agent["cwd"])
    given = [id(d) for fn in ast.walk(tree) if isinstance(fn, ast.FunctionDef) for d in fn.args.defaults + fn.args.kw_defaults]
    for node in ast.walk(tree):
        text = node.value if isinstance(node, ast.Constant) and id(node) not in given else None
        if isinstance(text, str) and re.search(r"\w", text) and len(text) < 300 and "\0" not in text:
            full = os.path.realpath(os.path.join(home, os.path.expanduser(text)))
            if full.startswith(home + os.sep) and os.path.exists(full) and full not in agent.get("wrote", ()):
                return text
    return None


def make(name, note=""):
    """Keep the function `name`, as it ran last in python, as a tool, or as a better version of one."""
    agent, item, asked = m.s["local"].agent, m.s["local"].item, name.strip()
    name = re.sub(r"^(?=\d)", "_", re.sub(r"\W+", "_", asked).strip("_"))
    if name in m.s["base"]:
        raise NotMade(f"{name} is a part of the program. Give the function another name, or change that part in python with "
                      f"m.edit({name!r}, old, new).")
    ran, old, done, bad = find(name, agent), m.show(name) if m.is_made(name) else None, {}, {}
    if ran is None:
        source, before = old, m.history(name)[-1].read_text() if len(m.history(name)) + 1 > agent["versions"].get(name, 0) else old
    else:
        gather(name, ran, agent["cwd"], done, bad)
        if ran is agent["ran"] and m.worked(agent["space"].get((re.match(rf"{name} = (\w+)$", ran.get(name) or "") or [0, name])[1]), agent) is False:
            raise NotMade(f"Not kept: every run of {name} failed so far. Run it in python until it comes to its end once, then call make.")
        if bad:
            raise NotMade(f"Not kept: {name} uses " + ", ".join(f"{n}, which {why}" for n, why in bad.items())
                          + f". Make that a parameter of {name} or put it inside, run {name} again, then call make.")
        node = ast.parse([*done.values()][-2 if done[name].startswith(name + " = ") else -1]).body[0]  # behind another name
        if isinstance(node, ast.AsyncFunctionDef) or node.args.posonlyargs:
            raise NotMade(f"{name} must be a normal function: not async (use asyncio.run inside it), without `/`.")
        top = [s for s in done.values() if s.startswith(("import ", "from "))]
        source, before = "\n\n\n".join(filter(None, ["\n".join(top), *[s for s in done.values() if s not in top]])) + "\n", old
        item["code"] = source
        m.define(name, source)
        for other in done if ran is agent["ran"] else ():  # such as a dict that was filled after it was written
            was, now = agent["space"].get(other), m.s["live"][name].get(other)
            if type(was) in (dict, list, set, str, int, float, tuple) and was != now:
                m.undo(name) if old else m.remove(name)
                raise NotMade(f"Not kept: {other} was changed after the line that made it. Build it in one statement or inside {name}, "
                              f"run {name} again, then call make.")
    version, signature = len(m.history(name)) + 1, inspect.signature(m._function(name))
    if not old:
        m.piece("proof").book(lambda rows: rows.pop(name, None))  # a new tool begins without a past
    agent["ran"].pop(name, None)
    agent["versions"][name], agent["space"][name] = version, getattr(m, name)
    same = before == source
    item.update(tool=name, event="improved" if old else "made", version=version, source=source, code=source, same=same,
                signature=f"{name}({', '.join(signature.parameters)})",
                change=m.piece("watch").changes(before, source)["rows"] if before and not same else None)
    path = path_in(source, agent)
    print(f"{name} is kept already as it is; what ran since then is not in it. If it should do something different, run "
          f"m.edit({name!r}, old, new) in python with the lines that change: that keeps it at once, under the same name." if same else
          f"{name}{signature} is {'version ' + str(version) if old else 'ready'}: call it directly"
          + (f" (the old one is back with m.undo('{name}'))" if old else "")
          + (f". It is called {name}: {asked} cannot be a name in Python" if name != asked else "")
          + (f". It is {done[name].split()[-1]}, which ran, under this name" if done and done[name].startswith(f"{name} = ") else "")
          + (f". {path!r} is written into it and belongs to this job only: make it a parameter, run it, and keep it again" if path else ""))
    item["call"] = item["signature"]
