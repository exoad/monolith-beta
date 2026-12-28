"""Runs Python in the persistent namespace of an agent, or of the user."""
import ast, sys, types


def summary(tree, code):
    """The call that says most about a piece of code: the last tool call, else the last statement."""
    body = [n for n in tree.body if not isinstance(n, (ast.FunctionDef, ast.ClassDef, ast.Import, ast.ImportFrom))]
    tools = [n for node in body for n in ast.walk(node)
             if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and m.is_tool(n.func.id)]
    others = [n for node in body for n in ast.walk(node) if isinstance(n, ast.Call)
              and not (isinstance(n.func, ast.Name) and n.func.id in ("print", "repr", "str", "len"))]
    others.sort(key=lambda n: len(ast.get_source_segment(code, n) or ""))
    node = (tools or others or body or tree.body or [None])[-1]
    text = " ".join((ast.get_source_segment(code, node) or "").split()) if node else ""
    return text if len(text) <= 300 else text[:200] + "…"


def python(code, item):
    """Run code statement by statement; returns the value of a last expression."""
    agent = m.s["local"].agent
    space, file = agent["space"], item["id"]
    space.setdefault("__name__", "__python__")
    space["m"] = m
    if agent is not m.s.get("user"):  # to the user everything is there by name already
        for name in m.s["bare"] | set(m.s["tools"]):
            if m.is_tool(name):
                space.setdefault(name, getattr(m, name))
        seen = space.setdefault("user", types.SimpleNamespace())
        if type(seen) is types.SimpleNamespace:  # what the level above has: its variables
            seen.__dict__.clear()
            seen.__dict__.update({k: v for k, v in (m.s.get("user") or {"space": {}})["space"].items() if k == "_" or k[0] != "_" and k != "m"})
    sys.modules["m"] = m  # some models write `import m`
    tree = ast.parse(code, file)
    if "sqlite3" in code:  # each run has a thread of its own, and a connection must still work in the next
        import functools, sqlite3
        if not isinstance(sqlite3.connect, functools.partial):
            sqlite3.connect = functools.partial(sqlite3.connect, check_same_thread=False)
    item["call"] = summary(tree, code)
    for node in tree.body:
        if node is tree.body[-1] and isinstance(node, ast.Expr):
            value = eval(compile(ast.Expression(node.value), file, "eval"), space)
            space["_"] = value if value is not None else space.get("_")
            return value
        exec(compile(ast.Module([node], []), file, "exec"), space)
        m.piece("make").note(agent["ran"], code, [node])
