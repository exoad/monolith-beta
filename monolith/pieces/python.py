"""Runs the agent's Python in its persistent namespace."""
import ast, sys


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
    for name in m.s["bare"] | set(m.s["tools"]):
        if m.is_tool(name):
            space.setdefault(name, getattr(m, name))
    sys.modules["m"] = m  # some models write `import m`
    tree = ast.parse(code, file)
    item["call"] = summary(tree, code)
    for node in tree.body:
        if node is tree.body[-1] and isinstance(node, ast.Expr):
            return eval(compile(ast.Expression(node.value), file, "eval"), space)
        exec(compile(ast.Module([node], []), file, "exec"), space)
        m.piece("make").note(agent["ran"], code, [node])
        if isinstance(node, ast.FunctionDef):
            m.piece("worked").follow(space.get(node.name), agent)
