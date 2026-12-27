"""A structure as a few plain rows instead of its repr: a list of dicts as columns, a dict as name and value."""
import ast, collections, dataclasses, datetime, decimal, enum, fractions, functools, itertools, pathlib, types, uuid

LISTS = (list, tuple, set, frozenset, range, collections.deque, type({}.keys()), type({}.values()), type({}.items()))
DICTS = (dict, collections.UserDict, types.MappingProxyType)
PLAIN = (bool, float, complex, decimal.Decimal, fractions.Fraction, datetime.date, datetime.time, datetime.timedelta, pathlib.PurePath,
         uuid.UUID)
ROWS, COLUMNS, LETTERS = 3, 8, 60  # as much as is ever looked at


def shape(value):
    """{"rows": the last rows as short texts, "count", "word"} of a structure, {"word": its type} of an object that has
    only a repr, None of a plain value. It looks at a few parts only and never fails."""
    try:
        value = several(value)
        found = pairs(value)
        if found is not None:
            some, count = found
            return {"rows": [[cell(key), cell(one)] for key, one in some], "count": count, "word": "item"}
        if isinstance(value, LISTS):
            some = last(value)
            table = bool(some) and all(pairs(one) is not None or isinstance(one, (list, tuple)) for one in some)
            return {"rows": [cells(one) if table else [cell(one)] for one in some], "count": len(value), "word": "row" if table else "item"}
        if value is None or isinstance(value, (str, bytes, int, enum.Enum, *PLAIN)):
            return None
        return {"rows": [], "count": None, "word": type(value).__name__[:LETTERS]}
    except Exception:
        return None


def several(value):
    """Of a tuple of several results the first that holds something; a tuple of tuples or dicts is a table itself."""
    if type(value) is not tuple or value and all(isinstance(one, (tuple, *DICTS)) for one in value) and len(set(map(type, value))) == 1:
        return value
    parts = [one for one in value[:COLUMNS] if isinstance(one, (*LISTS, *DICTS)) or pairs(one) is not None]
    return next((one for one in parts if not hasattr(one, "__len__") or len(one)), parts[0] if parts else value)


def pairs(value):
    """(the last names and values, how many there are) of a dict, a dataclass or a named tuple; else None."""
    if isinstance(value, DICTS):
        return last(value.items()), len(value)
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        names = [field.name for field in dataclasses.fields(value)]
    elif isinstance(value, tuple) and hasattr(value, "_fields"):
        names = value._fields
    else:
        return None
    return [(name, getattr(value, name, "")) for name in names[-ROWS:]], len(names)


def last(value):
    try:
        return list(itertools.islice(reversed(value), ROWS))[::-1]
    except TypeError:  # it has no order
        return list(itertools.islice(value, ROWS))


def cells(one):
    """One row of a table: its first values."""
    if isinstance(one, DICTS):
        return [cell(x) for x in itertools.islice(one.values(), COLUMNS)]
    if dataclasses.is_dataclass(one):
        return [cell(getattr(one, field.name, "")) for field in dataclasses.fields(one)[:COLUMNS]]
    return [cell(x) for x in one[:COLUMNS]]


def cell(value, deep=True):
    if isinstance(value, str):
        text = " ".join(value[:20 * LETTERS].split())
        return m.piece("short").cut(m.short(text), LETTERS) if "/" in text else text[:LETTERS]
    if value is None:
        return ""
    if isinstance(value, enum.Enum):
        return str(value.name)[:LETTERS]
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value) if value.bit_length() < 200 else "a very large number"
    if isinstance(value, pathlib.PurePath):
        return cell(str(value))
    if isinstance(value, PLAIN):
        return str(value)[:LETTERS]
    if isinstance(value, (*LISTS, *DICTS)):
        some = list(itertools.islice(value, ROWS)) if deep else []
        if some and not isinstance(value, DICTS) and not any(isinstance(x, (*LISTS, *DICTS)) for x in some):
            return (", ".join(cell(x, False) for x in some) + ", …" * (len(value) > ROWS))[:LETTERS]
        return f"{len(value)} item{'s' * (len(value) != 1)}"
    return f"{len(value)} bytes" if isinstance(value, bytes) else type(value).__name__[:LETTERS]


def words(found):
    """What stands in one row for it: 6 rows."""
    count, word = found.get("count"), found["word"]
    return word if count is None else f"{count} {word}{'s' * (count != 1)}"


def columns(rows, width, head=0):
    """Rows of texts as aligned columns of spans; the widest are cut until all fit. The first `head` rows are names."""
    wide = max(map(len, rows), default=0)
    rows = [[*map(m.piece("short").round_off, row), *[""] * (wide - len(row))] for row in rows]
    kept = [i for i in range(wide) if any(row[i] for row in rows)]
    sizes = [max(m.cells(row[i]) for row in rows) for i in kept]
    while sizes and sum(sizes) + 2 * (len(sizes) - 1) > width:
        if max(sizes) <= 6 and len(sizes) > 1:
            sizes.pop()
        elif max(sizes) <= 1:
            break
        else:
            sizes[sizes.index(max(sizes))] -= 1
    out = []
    for row in rows:
        spans = []
        for i, size in zip(kept, sizes):
            text = m.piece("short").cut(row[i], size)
            gap = " " * (size - m.cells(text))
            right = all(number(other[i]) for other in rows[head:])
            spans += [["  " * bool(spans) + gap * right, "text"], [text, "number" if number(row[i]) else "text"], [gap * (not right), "text"]]
        out.append([span for span in spans if span[0]])
    return out


def number(text):
    return not text or text[-1:].isdigit() and text.replace(".", "", 1).lstrip("-").isdigit()


# ---- a repr that was printed ----

@functools.lru_cache(64)
def read(text):
    """[the structure that this one line is the repr of], or None. Nothing in it is run: Point(x=1) becomes {"x": 1}."""
    def value(node):
        if isinstance(node, ast.Dict):
            return {str(value(k)): value(v) for k, v in zip(node.keys, node.values) if k}
        if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
            return (tuple if isinstance(node, ast.Tuple) else list)(map(value, node.elts))
        if isinstance(node, ast.Call) and node.keywords and not node.args:
            return {k.arg or "": value(k.value) for k in node.keywords}
        if isinstance(node, ast.Call) and node.args and isinstance(node.args[-1], (ast.Dict, ast.List, ast.Set)):
            return value(node.args[-1])  # OrderedDict({...}), deque([...])
        return node.value if isinstance(node, ast.Constant) else ast.unparse(node)
    if text[-1:] not in tuple("]})"):
        return None
    try:
        found = value(ast.parse(text, mode="eval").body)
    except (SyntaxError, ValueError, MemoryError, RecursionError):
        return None
    return [found] if isinstance(found, (list, tuple, dict)) else None


def pretty(text, width):
    """All of a printed structure, as lines of spans: every part of it by itself, one row for each entry."""
    found, out = read(text), []
    if not found:
        return None
    value = found[0]
    parts = value if isinstance(value, tuple) and several(value) is not value else [value]
    for part in parts:
        out += [[]] if out else []
        if isinstance(part, list) and part and all(isinstance(one, dict) and one.keys() == part[0].keys() for one in part) and part[0]:
            rows = [[str(name) for name in part[0]]] + [[" ".join(str(x).split()) if x is not None else "" for x in one.values()] for one in part]
            if sum(max(m.cells(row[i]) for row in rows) + 2 for i in range(len(rows[0]))) <= width + 2:
                head, *body = columns(rows, width, 1)
                out += [[[span[0], "soft"] for span in head], *body]
                continue
        if isinstance(part, dict):
            lines = [f"{name}: {one if isinstance(one, str) else repr(one)}" for name, one in part.items()]
        else:
            lines = [one if isinstance(one, str) else repr(one) for one in (part if isinstance(part, (list, tuple)) else [part])]
        out += [s for text in lines or [repr(part)] for line in text.split("\n") for s in m.piece("wrap").spans(m.highlight(line, "output", "text"), width)]
    return out
