"""Colors for code, shell commands and output. Each color has one job; the names are in theme."""
import builtins
import re

PYTHON = set("def return if elif else for while in not and or is import from as with try except finally raise class lambda yield await async pass break continue None True False global nonlocal del assert".split())
OTHER = PYTHON | set("function const let var new this null true false export default switch case struct fn pub use mut impl match func go type package echo then fi do done esac".split())
OWN = {n for n in dir(builtins) if n.islower()} | {"self", "cls"}
PART = re.compile(r"(?P<note>#.*$|//.*$)|(?P<string>[rbfuRBFU]{0,2}(?:\"(?:\\.|[^\"\\])*(?:\"|$)|'(?:\\.|[^'\\])*(?:'|$)))|(?P<name>[^\W\d]\w*)|(?P<number>\d[\w.]*)|(?P<space>\s+)|(?P<rest>.)")
SHELL = re.compile(r"(?P<split>\|\||&&|[|;&]|\d?>>?(?:&\d|\s*/dev/null)?)|(?P<string>\"(?:\\.|[^\"\\])*(?:\"|$)|'[^']*(?:'|$))|(?P<flag>(?<!\S)--?[\w][\w-]*)|(?P<word>[^\s|;&\"'<>]+)|(?P<space>\s+)|(?P<rest>.)")
SAID = re.compile(r"(?P<url>https?://[^\s\"'<>)\]]+)|(?P<path>(?<![\w/.:-])(?:~|\.{1,2})?/[\w.@+%-]+(?:/[\w.@+%-]+)*/?(?::\d+)*(?!\w)|(?<![\w/.:-])[\w@+-]+(?:/[\w.@+-]+)*\.[A-Za-z][A-Za-z0-9]{1,4}(?![\w.(/-]))"
                  r"|(?P<wrong>\b[A-Z]\w*(?:Error|Exception)\b|\b(?:ERROR|FATAL|FAILED|MISSING)\b|\b(?:[Ee]rror|[Ff]atal|[Ff]ailed)(?=:|\s*$))|(?P<warn>\bWARN(?:ING)?\b|\b[Ww]arning(?=:)|\b[A-Z]\w+Warning\b)"
                  r"|(?P<good>\b(?:OK|PASS(?:ED)?)\b)|(?P<string>\"[^\"]{1,80}\"|(?<!\w)'[^']{1,80}'(?!\w))|(?P<number>(?<![\w.:/@-])[-+]?\d+(?:[.,:]\d+)*%?(?![\w/@-]|[.:]\w))")
TONES = {"url": "input underline", "path": "input", "wrong": "error", "warn": "warn", "good": "string", "string": "string", "number": "number"}


def add(out, text, style):
    if out and out[-1][1] == style:
        out[-1][0] += text
    elif text:
        out.append([text, style])


def highlight(line, lang="python", base="text"):
    """One line as colored spans. lang: a language, "shell", "output" or "text"."""
    line = m.piece("tail").CODES.sub("", line)
    if lang in ("text", "diff", ""):
        return [[line, base]]
    if lang in ("sh", "bash", "zsh", "shell", "console"):
        return shell(line, "text")
    if lang == "output":
        return said(line, base)
    out, words, depth, before = [], PYTHON if lang in ("python", "py") else OTHER, 0, ""
    for p in PART.finditer(line):
        t, kind = p.group(), p.lastgroup
        after = line[p.end():].lstrip()
        style = base
        if kind == "note":
            style = "side italic" if t[0] == "#" or lang not in ("python", "py") else base
        elif kind in ("string", "number"):
            style = kind
        elif kind == "name":
            if t in words:
                style = "keyword"
            elif before in ("def", "class", "function", "fn", "func"):
                style = "tool bold"
            elif before != "." and t in OWN:
                style = "builtin"
            elif after[:1] == "(":
                style = "tool"
            elif depth and re.match(r"=(?!=)", after) or before == ".":
                style = "input"
        elif kind == "rest":
            depth += (t in "([{") - (t in ")]}")
            style = "soft"
        if style == "side italic" and t[0] != "#" and lang in ("python", "py"):
            style = base
        add(out, t, style)
        before = t if kind != "space" else before
    return out or [["", base]]


def shell(line, base="string"):
    """A command: the program, its flags, and the rest."""
    out, first = [], True
    for p in SHELL.finditer(line):
        t, kind = p.group(), p.lastgroup
        style = {"split": "soft", "string": "string", "flag": "input", "rest": "soft"}.get(kind, base)
        if kind == "word" and first and not re.match(r"\w+=", t):
            style, first = "builtin", False
        elif kind == "split" and ">" not in t:
            first = True
        add(out, t, style)
    return out or [["", base]]


def said(line, base):
    """What a program printed: paths, numbers, addresses, errors and warnings stand out."""
    if re.match(r"\s*[\[{(].*[\]})]\s*$", line) and re.search(r"['\"\d]", line) and not re.match(r"\s*\[\w+\]", line):
        return highlight(line, "python", base)
    out, at = [], 0
    for p in SAID.finditer(line):
        add(out, line[at:p.start()], base)
        add(out, p.group(), TONES[p.lastgroup])
        at = p.end()
    add(out, line[at:], base)
    return out or [["", base]]


def lines(texts, lang="python", base="text"):
    """Several lines; a string that goes over more than one keeps one color."""
    out, quote = [], None
    for line in texts:
        spans = []
        if quote:
            end = line.find(quote)
            if end < 0:
                out.append([[line, "string"]])
                continue
            spans, line, quote = [[line[:end + 3], "string"]], line[end + 3:], None
        found = re.search(r"[rbfu]{0,2}(\"\"\"|\'\'\')", line) if lang in ("python", "py") else None
        if found and line.count(found[1]) % 2 and "#" not in line[:found.start()]:
            quote = found[1]
            spans += [s for s in m.highlight(line[:found.start()], lang, base) if s[0]] + [[line[found.start():], "string"]]
        elif line or not spans:
            spans += m.highlight(line, lang, base)
        out.append(spans)
    return out
