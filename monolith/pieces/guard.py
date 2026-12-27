"""Decides what the user is asked about before it happens."""
import glob, os, re, shlex, sys

KINDS = [
    ("install software", r"\b(pip3?|uv|pipx|conda|gem|cargo|brew|port|apt(-get)?|dnf|yum|npm|pnpm|yarn)\s+(-\S+\s+)*"
     r"(install|i|add|upgrade|update|tap|reinstall)\b|\buv pip install|(curl|wget)\b[^|]*\|\s*(sudo\s+)?(ba|z)?sh\b"
     r"|\bself-update\b|\b(yt-dlp|youtube-dl|gallery-dl)\s+(-U|--update)\s*$"),
    ("read browser cookies, passwords or keys", r"cookies-from-browser|/Cookies(?![.\w])|cookies\.sqlite|Login Data"
     r"|logins\.json|\bsecurity\s+(find|dump|export)|Keychains?/|(?<!\w)\.ssh(?!/(known_hosts|config|[\w.@-]*\.pub\b)|[\w.-])|\bid_(rsa|ed25519)(?!\w*\.pub\b)"
     r"|\.aws/credentials|\.netrc|\.config/gh/hosts|\bgh\s+auth\s+token"),
    ("use administrator rights", r"(^|[;&|\s])(sudo|su|doas)\s"),
    ("change what others use, or what nobody can bring back",
     r"\bgit\b[^;&|\n]*\spush\b[^;&|\n]*\s(-\w*[fd]\w*\b|--(force|mirror|delete|prune)|[+:]\w)"
     r"|\b(kubectl|helm|gh|aws|gcloud)(\s[^;&|\n]*)?\s((delete|terminate)(-\S+)?|uninstall|rb|s3 rm)(\s|$)"
     r"|\b(terraform|tofu)\s[^;&|\n]*\b(destroy|apply)\b"),
    ("change your shell or your scheduled jobs", r"(^|[;&|\s])crontab\b(?!\s+-l)|(>|\btee\s|\bsed\s+-i)[^;&|\n]*"
     r"[\s/~>]\.(zshrc|zprofile|zshenv|zlogin|bashrc|bash_profile|bash_login|profile)\b|(>|\bcp\s|\bmv\s)[^;&|\n]*/LaunchAgents/"),
    ("leave a program running", r"(^|[;&|\s])(nohup|setsid|disown)\s|(?<![&>\d])&(?![&>\d])"),
]
SECRET = re.compile(r"(?:^|\b(?:cat|bat|less|more|head|tail|grep|rg|sed|awk|source|base64|scp|curl)\s[^|;&>\n]*?|<\s*|(?:^|\s)\.\s+)"
                    r"(?P<path>[^\s'\"@=]*\.env(?:\.(?!example|sample|template)\w+)?)(?![\w.])")
GLOB = re.compile(r"[*?\[]")
CACHES = re.compile(r"/(__pycache__|\.cache|Library/Caches)/")
SAID = {"delete": "Delete", "overwrite": "Overwrite", "move": "Move away", "empty": "Empty",
        "undo": "Throw away the unsaved work"}
UNTIL = {"message": "until your next message", "once": "for one step only", "chat": "for the whole chat"}
SHELLS = {"sh", "bash", "zsh", "dash", "ksh"}
CODE = {"python", "python2", "python3", "perl", "ruby", "node", "php"}
# Programs that run another one, with their options that take a value.
WRAPPERS = {"sudo": "ugpChDRT", "doas": "uC", "env": "uCSP", "nice": "n", "timeout": "ks", "stdbuf": "ioe", "nohup": "",
            "command": "", "exec": "a", "builtin": "", "time": "", "busybox": "", "setsid": "", "caffeinate": "t"}
KEYWORDS = {"if", "then", "else", "elif", "do", "while", "until", "!", "{", "}", "done", "fi", "esac"}
REMOVERS = {"rm", "rmdir", "unlink", "trash", "shred", "srm"}
DELETES = re.compile(r"\b(rm|rmdir|unlink|shred|srm|trash|truncate|mv|rmtree|removedirs|rmSync|rmdirSync|unlinkSync)\b"
                     r"|\bos\.(remove|rename|replace)\b|(?<![.\w])remove\(|\.rename\(|shutil\.move|File\.delete"
                     r"|FileUtils|\s-delete\b")
FRESH = "\0fresh"  # a path that mktemp makes in this very command


class NotAllowed(Exception):
    expected = True


def braces(texts):
    """x{a,b} as xa and xb; a range as {1..9} becomes *."""
    out = []
    while texts and len(out) + len(texts) < 500:
        text = texts.pop()
        found = re.search(r"\{([^{}]*(,|\.\.)[^{}]*)\}", text)
        if not found:
            out.append(text)
            continue
        parts = found[1].split(",") if found[2] == "," or "," in found[1] else ["*"]
        texts += [text[:found.start()] + part + text[found.end():] for part in parts]
    return None if texts else out


def within(path, folder):
    return path == folder or path.startswith(folder.rstrip("/") + "/")


def made():
    """Paths outside the folder that this session made itself."""
    return m.s["agent"].setdefault("made", set())


def outside(path, follow, root):
    """True if a path is not the agent's to change: not in its folder, its temporary folder, or made by it.
    The store of the program is never, wherever it lies."""
    if follow:
        full = os.path.realpath(path)
    else:
        full = os.path.join(os.path.realpath(os.path.dirname(path)), os.path.basename(path))
    store, home = os.path.realpath(m.s["home"]), os.path.realpath(os.path.expanduser("~"))
    if within(full, store) or within(store, full):
        return True
    if within(home, root):  # started at home: all that the user owns is not one project
        root = "/dev/null"
    return not (within(full, root) or m.s.get("temp") and within(full, os.path.realpath(m.s["temp"]))
                or any(within(full, own) for own in made()))


def closing(text, at):
    """The place of the bracket that closes the one before `at`."""
    depth, quote = 1, ""
    while at < len(text):
        char = text[at]
        if char == "\\" and quote != "'":
            at += 1
        elif quote:
            quote = "" if char == quote else quote
        elif char in "'\"":
            quote = char
        elif char in "()":
            depth += 1 if char == "(" else -1
            if not depth:
                return at
        at += 1
    raise ValueError("a bracket is not closed")


def dollar(text, at):
    """One $... or `...` at this place: (part of a word, the place after it)."""
    if text[at] == "`":
        end = text.index("`", at + 1)
        return ("run", text[at + 1:end]), end + 1
    if text.startswith("$((", at):
        return ("odd", ""), closing(text, at + 2) + 1
    if text.startswith("$(", at):
        end = closing(text, at + 2)
        return ("run", text[at + 2:end]), end + 1
    if found := re.compile(r"\$(\w+)|\$\{(\w+)\}").match(text, at):
        return ("var", found[1] or found[2]), found.end()
    if found := re.compile(r"\$\{(\w+)%%?[^${}`'\"\\/]+\}").match(text, at):
        return ("cut", found[1]), found.end()
    if text.startswith("${", at):
        return ("odd", ""), text.index("}", at) + 1
    if found := re.compile(r"\$[@*#?$!-]").match(text, at):
        return ("odd", ""), found.end()
    return ("text", "$"), at + 1


def scan(text):
    """Shell text as tokens: ("op", text), ("word", parts) and ["here", text]."""
    out, word, at, waiting = [], None, 0, []

    def end():
        nonlocal word
        if word is not None:
            out.append(("word", word))
        word = None

    while at < len(text):
        char = text[at]
        if char in " \t":
            end()
        elif char == "\\":
            if text[at + 1:at + 2] != "\n":
                word = (word or []) + [("quoted", text[at + 1:at + 2])]
            at += 1
        elif char == "'":
            stop = text.index("'", at + 1)
            word, at = (word or []) + [("quoted", text[at + 1:stop])], stop
        elif char == '"':
            word, at = (word or []) + [("quoted", "")], at + 1
            while text[at:at + 1] != '"':
                if at >= len(text):
                    raise ValueError("a quote is not closed")
                if text[at] in "$`":
                    part, at = dollar(text, at)
                    word.append(part)
                    continue
                if text[at] == "\\" and text[at + 1:at + 2] in tuple('"\\$`'):
                    at += 1
                word.append(("quoted", text[at]))
                at += 1
        elif char in "$`":
            part, at = dollar(text, at)
            word = (word or []) + [part]
            continue
        elif char == "#" and word is None:
            at = text.find("\n", at)
            if at < 0:
                break
            continue
        elif char in "<>" and text[at + 1:at + 2] == "(":
            stop = closing(text, at + 2)
            word, at = (word or []) + [("run", text[at + 2:stop])], stop
        elif char in ";&|()<>\n":
            op = re.compile(r"<<<|<<-?|<&|<>|<|&>>|&>|&&|>>|>&|>\||>|\|\||\|&|;;|.", re.S).match(text, at)[0]
            if char in "<>" and word and all(kind == "text" and part.isdigit() for kind, part in word):
                word = None
            end()
            at += len(op)
            if op in ("<<", "<<-"):
                found = re.compile(r"\s*(['\"\\]?)([\w.-]+)\1?").match(text, at)
                if not found:
                    raise ValueError("a here-document without a name")
                out.append(["here", ""])
                waiting.append((out[-1], found[2]))
                at = found.end()
                continue
            out.append(("op", op))
            if op == "\n":
                for here, name in waiting:
                    stop = re.compile(rf"^\t*{re.escape(name)}$", re.M).search(text, at)
                    here[1] = text[at:stop.start() if stop else len(text)]
                    at = stop.end() if stop else len(text)
                waiting = []
            continue
        else:
            word = (word or []) + [("text", char)]
        at += 1
    end()
    return out


def bare(command):
    """A command without what is only text in it: comments, quotes, and here-documents. What a shell reads stays."""
    try:
        tokens = scan(command)
    except (ValueError, IndexError):
        return re.sub(r"'[^']*'|\"[^\"]*\"", "''", command)
    out, first, shell, any_shell = [], True, False, False  # the name of a program counts, quoted or not
    for kind, said in tokens:
        if kind == "op":
            out.append({"&": "&", "&&": ";"}.get(said) or said.replace("&", ""))
            first, shell = True, False
        elif kind == "word":
            text = "".join(f"$( {bare(part)} )" if one == "run" else part for one, part in said)
            quoted = any(one == "quoted" for one, part in said)
            out.append(text if first or not quoted else f"; {bare(text)} ;" if shell else "''")
            shell = shell or os.path.basename(text) in (*SHELLS, "ssh")
            first, any_shell = False, any_shell or shell
    return " ".join([*out, *(bare(said) for kind, said in tokens if kind == "here" and any_shell)])


class Reader:
    """Follows a shell command, folder by folder, and notes in .found what it deletes or overwrites outside."""

    def __init__(self, root, folder, home):
        self.root, self.dirs, self.home = os.path.realpath(root), [folder], home
        self.vars, self.stack, self.found, self.new, self.any, self.named, self.deleted = {}, [], [], set(), False, set(), set()
        self.earlier = False  # something ran before in this command, and may have made files

    # words and paths

    def child(self):
        """Another reader that begins where this one is."""
        reader = Reader(self.root, self.dirs[0], self.home)
        reader.dirs, reader.vars, reader.named, reader.earlier = list(self.dirs), {**self.vars}, self.named, self.earlier
        reader.deleted = self.deleted
        return reader

    def values(self, word, loose=False):
        """What a word can be: a list of texts, or None if that cannot be known. With loose, log_$X is log_*."""
        start = "".join(part for kind, part in word if kind in ("text", "quoted"))
        loose = loose and start and start[0] != "~" and "/" not in start and ".." not in start and (
            next(kind for kind, part in word if part) in ("text", "quoted"))
        out, plain = [""], "".join(part for kind, part in word if kind == "text")
        for kind, part in word:
            if kind == "run":
                script = part.strip()
                if script == "pwd":
                    more = None if None in self.dirs else self.dirs
                elif re.fullmatch(r"mktemp( -[dqu]+)*( -t [\w.-]+)?", script):
                    more = [FRESH]
                else:
                    more = None
            elif kind == "var":
                more = {"HOME": [self.home], "PWD": None if None in self.dirs else self.dirs}.get(
                    part, self.vars.get(part))
            elif kind == "cut":  # ${x%.wav}: some name in the same folder
                more = self.vars.get(part) and [os.path.join(os.path.dirname(text), "*") for text in self.vars[part]]
            else:
                more = None if kind == "odd" else [part]
            more = ["*"] if more is None and loose else more
            if more is None or len(out) * len(more) > 200:
                return None
            out = [a + b for a in out for b in more]
        if word and word[0] == ("text", "~"):
            if len(word) > 1 and word[1] != ("text", "/"):
                return None
            out = [self.home + text[1:] for text in out]
        return braces(out) if "{" in plain else out

    def judge(self, verb, paths, follow=False, sure=True, literal=False):
        """Note what is there already and lies outside; with sure, also what cannot be known."""
        self.any = True
        for text in paths if paths is not None else [None]:
            for folder in self.dirs:
                full = self.place(text, folder)
                if full and verb != "undo":
                    these = glob.glob(full) if GLOB.search(full) and not literal else [full]
                    self.named.update(these), self.deleted.update(these if verb == "delete" else ())
                if full is None and sure:
                    self.found.append((verb, None))
                if not full or full.startswith("/dev/") or not outside(full, follow, self.root):
                    continue
                if verb == "overwrite" and CACHES.search(full):
                    continue
                there = set(glob.glob(full) if GLOB.search(full) and not literal else [])
                there |= {full} if os.path.lexists(full) else set()
                self.found += [(verb, path) for path in sorted(there) if outside(path, follow, self.root)]
                if not there and verb == "overwrite":
                    self.new.add(full)

    def place(self, text, folder):
        """The full path, None if it cannot be known, "" for a file that mktemp makes in this command."""
        text = text if text is None or text.startswith(FRESH) else os.path.join(folder or "", text)
        if text is None or not text.startswith(("/", FRESH)) or text.startswith(FRESH) and ".." in text \
                or FRESH in text[1:]:
            return None
        if text.startswith(FRESH):
            return ""
        head, name = os.path.split(text)
        if name in ("", ".."):
            return os.path.realpath(text)
        return os.path.join(os.path.realpath(head), name) if "/.." in head else os.path.normpath(text)

    # commands

    def read(self, text):
        """Go through a shell text; one that cannot be read counts if it mentions deleting."""
        try:
            tokens = scan(text)
        except (ValueError, IndexError):
            if DELETES.search(text):
                self.any = True
                self.found.append(("delete", None))
            return
        words, writes, adds, heres, piped, target = [], [], [], [], False, None
        for token in [*tokens, ("op", "\n")]:
            if token[0] == "here":
                heres.append(token[1])
            elif token[0] == "word":
                if target in (">", ">|", "&>", ">&"):
                    writes.append(token[1])
                elif target in (">>", "&>>"):
                    adds.append(self.values(token[1]))
                elif target == "<<<":
                    heres.append("".join(part for _, part in token[1]))
                elif target is None:
                    words.append(token[1])
                target = None
            elif token[1] in (">", ">|", "&>", ">&", ">>", "&>>", "<", "<<<", "<&", "<>"):
                target = token[1]
            else:
                op, before = token[1], (list(self.dirs), {**self.vars})
                self.makes(adds)
                self.command(words, writes, heres, op, piped, text)
                if op in ("|", "|&") or piped or op == "&":
                    self.dirs, self.vars = before
                piped = op in ("|", "|&")
                if op == "(":
                    self.stack.append((list(self.dirs), {**self.vars}))
                elif op == ")" and self.stack:
                    self.dirs, self.vars = self.stack.pop()
                words, writes, adds, heres, target = [], [], [], [], None
        if self.any and re.search(r"[\w-]+\s*\(\)\s*[{(]|\bfunction\s+\w", text):
            self.found.append(("delete", None))

    def inner(self, text):
        """Text that a second shell or eval runs: any delete in it is worth a question."""
        reader = self.child()
        reader.read(text)
        self.found += reader.found or [("delete", None)] * reader.any
        self.any |= reader.any
        self.new |= reader.new

    def command(self, words, writes, heres, op, piped, text):
        for word in words + writes:
            for kind, part in word:
                if kind == "run":
                    reader = self.child()
                    reader.read(part)
                    self.found, self.any = self.found + reader.found, self.any or reader.any
                    self.new |= reader.new
        for word in writes:
            values = self.values(word, True)
            if values and all(re.fullmatch(r"\d+|-", value) for value in values):
                continue
            self.judge("overwrite", values, follow=True)
        plain = ["".join(part for _, part in word) for word in words]
        while plain and plain[0] in KEYWORDS:
            words, plain = words[1:], plain[1:]
        if plain[:1] == ["for"] and plain[2:3] == ["in"]:
            found = [self.values(word) for word in words[3:]]
            self.vars[plain[1]] = None if None in found else sum(found, [])
            return
        given = words[1:] if plain[:1] and plain[0] in ("export", "local", "declare", "readonly", "typeset") else words
        while given and (found := re.match(r"(\w+)=", "".join(p if k == "text" else "\0" for k, p in given[0]))):
            value, name = self.values(given[0][len(found[0]):]), found[1]
            if len(given) == 1 or given is not words:
                old = self.vars.get(name, [])
                self.vars[name] = None if value is None or old is None else old + value
            given = given[1:]
        values = [self.values(word, plain[0] == "mv" and word is given[-1]) for word in given]
        while values and values[0] and os.path.basename(values[0][0]) in WRAPPERS:
            name = os.path.basename(values.pop(0)[0])
            while values and values[0] and (values[0][0].startswith("-") or name == "env" and "=" in values[0][0]):
                option = values.pop(0)[0]
                if len(option) == 2 and option[1] in WRAPPERS[name]:
                    values = values[1:]
            if name == "timeout":
                values = values[1:]
        for name in {os.path.basename(value) for value in (values or [None])[0] or []}:
            self.program(name, values[1:], heres, op, piped, text)
            self.earlier |= name not in m.piece("circle").READS or bool(writes)

    def program(self, name, args, heres, op, piped, text):
        """One program with its arguments; an argument is a list of possible texts, or None."""
        flags, paths, only = [], [], False
        for arg in args:
            if arg == ["--"]:
                only = True
            elif not only and arg and arg[0].startswith("-") and len(arg[0]) > 1:
                flags.append(arg[0])
            else:
                paths.append(arg)
        short = "".join(flag[1:] for flag in flags if not flag.startswith("--"))
        said = " ".join((arg or ["?"])[0] for arg in args)
        if name in ("cd", "pushd", "popd", "chdir"):
            return self.enter(name, [["-"]] if args == [["-"]] else paths, op)
        if name == "read":
            for arg in paths:
                self.vars[(arg or [""])[0]] = None
        elif name in REMOVERS:
            for arg in paths:
                self.judge("delete", arg)
        elif name == "mv":
            for arg in paths[:-1]:
                self.judge("move", arg)
            self.onto(paths, True)
        elif name == "truncate":
            sizes = {id(args[i + 1]) for i, arg in enumerate(args[:-1]) if arg in (["-s"], ["-r"])}
            for arg in paths:
                if id(arg) not in sizes:
                    self.judge("empty", arg, follow=True)
        elif name == "rsync":
            if "n" not in short and "--dry-run" not in flags and paths:
                strict = any(f.startswith(("--del", "--remove-source")) for f in flags)
                if not strict and "--ignore-existing" not in flags:
                    self.onto(paths, False)
                for arg in paths if any(f.startswith("--remove-source") for f in flags) else paths[-1:]:
                    if strict and arg and any(re.match(r"[^/]+:", value) for value in arg):
                        self.any = True
                        self.found.append(("delete", arg[0]))
                    elif strict:
                        self.judge("delete", arg)
        elif name in ("cp", "install", "ln") and len(paths) > 1 and (name != "ln" or "f" in short):
            self.onto(paths, False)
        elif name == "tee" and "a" not in short or name in ("sed", "perl") and re.search(r"(^|\s)-\w*i", said):
            for arg in paths if name == "tee" else paths[1:] or paths:
                self.judge("overwrite", arg, True, False)
        elif name in ("curl", "wget", "sort"):
            self.makes(args)
            for arg, after in zip(args, [*args[1:], None]):
                if re.fullmatch(r"-\w*O|--output-document" if name == "wget" else r"-\w*o|--output", (arg or [""])[0]):
                    self.judge("overwrite", after, True, False)
                elif re.match("--output(-document)?=", (arg or [""])[0]):
                    self.judge("overwrite", [value.partition("=")[2] for value in arg], True, False)
        elif name == "dd":
            for arg in paths:
                if arg and arg[0].startswith("of="):
                    self.judge("overwrite", [value[3:] for value in arg], True)
        elif name == "git":
            self.git(args)
        elif name == "find" and ("-delete" in flags or re.search(r"-(exec|ok)", said) and DELETES.search(said)) \
                or name in ("xargs", "parallel") and DELETES.search(said):
            self.any = True
            self.found.append(("delete", None))
        elif name == "eval":
            self.inner(said) if None not in args else self.found.append(("delete", None))
        elif name not in m.piece("circle").READS:
            self.makes(args)
        if name in SHELLS or name in CODE:
            self.code(name, args, heres, piped, text)

    def onto(self, paths, sure):
        """The last path is where files go: what is there already would be overwritten."""
        if len(paths) > 1 and paths[-1] is None and sure:
            self.found.append(("overwrite", None))
        for target in paths[-1] or [] if len(paths) > 1 else []:
            into = any(os.path.isdir(self.place(target, folder) or "/dev/null") for folder in self.dirs)
            names = [name for arg in paths[:-1] for text in arg or [] for name in self.names(text, not sure)]
            self.judge("overwrite", [os.path.join(target, name) for name in names] if into else [target], True, sure)

    def names(self, text, contents):
        """The names that a source gets in the folder where it goes; of a folder with a slash at the end, what is in it."""
        text = text + "*" if contents and text.endswith("/") else text.rstrip("/")
        found = [glob.glob(self.place(text, folder) or "") for folder in self.dirs] if GLOB.search(text) else []
        known = [os.path.basename(path) for path in sum(found, [])]
        return known if known and not self.earlier else [os.path.basename(text)]

    def makes(self, args):
        """Paths that a program is given and that do not exist yet are its own work, if they appear later."""
        for arg in args:
            for text in arg or []:
                text = text.partition("=")[2] if text.startswith("-") else text
                full = self.place(text, self.dirs[0]) if text and "\n" not in text else None
                if not full or GLOB.search(full) or os.path.lexists(full):
                    self.named.add(full)
                    continue
                while not os.path.isdir(os.path.dirname(full)):
                    full = os.path.dirname(full)
                self.new.add(full)

    def code(self, name, args, heres, piped, text):
        """Code given to a shell or a language on the command line, in a here-document or through a pipe."""
        scripts = list(heres)
        option = r"-[a-z]*c" if name in SHELLS or name.startswith("python") else r"-[a-zA-Z]*[eEr]"
        for flag, script in zip(args, args[1:]):
            if flag and re.fullmatch(option, flag[0]):
                if script is None and name in SHELLS:
                    self.found.append(("delete", None))
                scripts += script or [text]
                break
        else:
            if piped and all(arg and arg[0].startswith("-") for arg in args):
                if DELETES.search(text):
                    self.found.append(("delete", None))
                return
        for script in scripts:
            if name in SHELLS and script is not text:
                self.inner(script)
            elif DELETES.search(script):
                self.any = True
                self.found.append(("delete", None))

    def enter(self, name, paths, op):
        """cd and its relatives. If it may fail and the command goes on anyway, both folders are possible."""
        old = list(self.dirs)
        if name == "popd" or paths and paths[0] in (None, ["-"]):
            self.dirs = [None]
            return
        new = []
        for folder in self.dirs:
            for path in paths[0] if paths else [self.home]:
                if path.startswith(FRESH):
                    new.append(path)
                elif folder is None and not path.startswith("/"):
                    new.append(None)
                else:
                    new.append(os.path.normpath(os.path.join(folder or "/", path)))
        sure = op == "&&" or all(folder and os.path.isdir(folder) for folder in new)
        self.dirs = list(dict.fromkeys(new if sure else old + new))

    def git(self, args):
        """git clean and git reset --hard throw away work in the folder of the repository, git restore in a part of it."""
        before, words = list(self.dirs), [(arg or [None])[0] for arg in args]
        while words and (words[0] or "").startswith("-"):
            option = words.pop(0)
            if option == "-C" and words:
                self.enter("cd", [args[len(args) - len(words)]], "&&")
                words.pop(0)
            elif option == "-c":
                words = words[1:]
            elif option.startswith(("--git-dir", "--work-tree")):
                self.dirs = [None]
        name, rest = (words or [""])[0], [word or "" for word in words[1:]]
        short = "".join(word[1:] for word in rest if re.match(r"-\w", word))
        forced, tops = "f" in short or "--force" in rest, []
        if name == "clean" and forced and "n" not in short and "--dry-run" not in rest:
            tops = self.dirs
        elif name == "reset" and "--hard" in rest or name in ("checkout", "switch") and forced:
            for folder in self.dirs:
                top = folder
                while top and not os.path.exists(os.path.join(top, ".git")) and top != "/":
                    top = os.path.dirname(top)
                tops.append(folder if top == "/" else top)
        elif name == "checkout" and {"--", "."} & set(rest) or name == "restore" and (
                not {"--staged", "-S"} & set(rest) or {"--worktree", "-W"} & set(rest)):
            for path in rest[rest.index("--") + 1:] if "--" in rest else [word for word in rest if word[:1] != "-"]:
                for full in [self.place(path, folder) for folder in self.dirs]:
                    tops.append(full if not full or os.path.isdir(full) else os.path.dirname(full))
        for folder in tops:
            self.judge("undo", None if folder is None else [folder], follow=True)
        self.dirs = before


def path_at(path, fd):
    """The full path of a file that Python names relative to an open folder."""
    path = os.fsdecode(path)
    if os.path.isabs(path) or fd in (None, -1):
        return os.path.join(os.getcwd(), path)
    try:
        import fcntl
        folder = os.fsdecode(fcntl.fcntl(fd, fcntl.F_GETPATH, bytes(1024)).rstrip(b"\0"))
    except (ImportError, AttributeError):
        folder = os.readlink(f"/proc/self/fd/{fd}")
    return os.path.join(folder, path)


def typed(command, event, args):
    """What a started program is given, as shell text: the script itself for a shell, else each argument quoted."""
    if event in ("subprocess.Popen", "os.exec", "os.posix_spawn") and not isinstance(args[1], (str, bytes)):
        argv = [os.fsdecode(part) for part in args[1] or []]
        flag = next((i for i, part in enumerate(argv) if i and re.fullmatch(r"-[a-z]*c", part)), None)
        shell = argv and os.path.basename(argv[0]) in SHELLS and flag and len(argv) > flag + 1
        command = argv[flag + 1] if shell else shlex.join(argv)
    return command.removeprefix("set -o pipefail\n")


def lost(command, event, args):
    """What a command or a Python call loses outside the folder: a Reader with .found and .new."""
    agent = getattr(m.s["local"], "agent", None) or m.s["agent"]
    folder, home = os.getcwd(), os.environ.get("HOME", "/")
    if event == "subprocess.Popen":
        folder = os.path.join(folder, os.fsdecode(args[2])) if args[2] else folder
    if event in ("subprocess.Popen", "os.exec", "os.posix_spawn"):
        env = args[-1] if hasattr(args[-1], "get") else {}
        home = os.fsdecode(env.get("HOME") or env.get(b"HOME") or home)
    reader = Reader(agent["cwd"], folder, home)
    if event in ("os.remove", "os.rmdir", "shutil.rmtree"):
        reader.judge("delete", [path_at(*args[:2])], literal=True)
    elif event in ("open", "os.truncate"):
        reader.judge("overwrite", [path_at(args[0], None)], follow=True, literal=True)
    elif event == "os.mkdir":
        reader.judge("overwrite", [path_at(args[0], args[2])], literal=True)
        reader.found = []
    elif event in ("os.rename", "shutil.move"):
        source, target = path_at(args[0], args[2] if len(args) > 2 else None), path_at(args[1], (*args, None, None)[3])
        if event == "shutil.move" and os.path.isdir(target):
            target = os.path.join(target, os.path.basename(source))
        reader.judge("move", [source], literal=True)
        reader.judge("overwrite", [target], literal=True)
        reader.new.discard(source)
        if reader.found and event == "shutil.move":
            reader.new.add(source)
    else:
        try:
            reader.read(command)
        except Exception:
            if DELETES.search(command):
                reader.found.append(("delete", None))
    return reader


def short(path):
    home = os.path.realpath(os.path.expanduser("~"))
    return "~" + path[len(home):] if home != "/" and within(path, home) else path


def questions(found, command):
    """One question for each kind of loss in each folder: {kind: (question, folder)}."""
    groups, out = {}, {}
    for verb, path in dict.fromkeys(found):
        whole = path and os.path.isdir(path) and not os.path.islink(path)
        groups.setdefault((verb, path if whole or not path else os.path.dirname(path), whole), []).append(path)
    for (verb, folder, whole), paths in groups.items():
        if folder is None:
            out[f"{verb} unknown files: {command}"] = (
                f"{SAID[verb]} files? It cannot be told beforehand which ones: {command.strip()}", None)
            continue
        thing = os.path.basename(paths[0]) if len(paths) == 1 else f"{len(paths)} files"
        if whole and verb != "undo":
            what = f"{SAID[verb]} the folder {short(folder)} with everything in it?"
        else:
            what = f"{SAID[verb]}{'' if whole else ' ' + thing} in {short(folder)}?"
        store = os.path.realpath(m.s["home"])
        if within(os.path.realpath(folder), store) or within(store, os.path.realpath(folder)):
            what += " Monolith keeps its own chats and tools there."
        out[f"{verb} {'all of' if whole else 'in'} {folder}"] = what, folder
    return out


def keyfile(text):
    """True if a command or a path reads the keys that Monolith itself keeps."""
    store, user = str(m.s["home"]), os.path.realpath(os.path.expanduser("~"))
    if os.path.realpath(text.split("\0")[0]) == store + "/keys.json":
        return True
    names = [store] + [top + store[len(user):] for top in ("~", "$HOME", "${HOME}") if within(store, user)]
    names = "(" + "|".join(map(re.escape, names)) + ")"
    return bool(re.search(names + r"(/\S*\*|.*keys\.json)|\b(grep|rg|cp|tar|zip|rsync|scp)\b[^;&|]*" + names + r"/?['\"]?(\s|$)", text, re.S)
                or "keys.json" in text and os.path.realpath(".") == store)


def private(text):
    """True for a command or a path that reads keys: the known places, and a .env that is there. ls shows only names."""
    text = re.sub(r"(^|[;&|\n]\s*)ls\s[^;&|\n<>$`]*", r"\1", text)
    if keyfile(text):
        return True
    found = SECRET.search(text)
    return bool(re.search(KINDS[1][1], text) or found and os.path.exists(os.path.expanduser(found["path"])))


def settled(kind, folder):
    """An answer given before, also for a whole folder above: True, False or None."""
    verb, allowed = kind.split()[0], m.s["agent"]["allowed"]
    while folder and folder != "/":
        if f"{verb} all of {folder}" in allowed:
            return allowed[f"{verb} all of {folder}"]
        folder = os.path.dirname(folder)
    return allowed.get(kind)


def until():
    """How long an answer counts, as the user chose it: a key of UNTIL."""
    chosen = m.config().get("yes")
    return chosen if chosen in UNTIL else "message"


def own():
    """True when the user has typed what happens now: nothing of the agent's, no tool and no changed part, takes part in it."""
    local, frame = m.s["local"], sys._getframe(1)
    if getattr(local, "agent", 0) is not m.s.get("user") or any(c.get("running") and m.is_made(c["name"]) for c in local.item["calls"]):
        return False
    while frame:
        name, file = str(frame.f_globals.get("__name__")), frame.f_code.co_filename
        if name[:6] == "piece." and m._changed(name[6:]) or file[:7] == "<python" and local.agent["id"] not in file:
            return False
        frame = frame.f_back
    return True


def need(kind, text, folder=None):
    """Go on only with a yes. It counts for this kind, and for files in this folder, as long as the user chose."""
    if own():
        return
    if sum(len(line) // 60 + 1 for line in text.splitlines()) > 10:  # nobody may allow what they cannot see whole
        error = NotAllowed("Not run: this needs the user's permission, and it is too long to show it whole in the "
                           "question. Do the part that needs permission in a short command of its own.")
        error.words = "not run: too long to ask about"
        raise error
    why = " ".join(str(m.s["local"].item["note"]).split())[:200]
    text += f"\nThe agent's reason: {why}" * bool(why) + f"\nYes counts {UNTIL[until()]}, also for more of this" + (
        " in that folder." if folder else ".")
    if not m.piece("ask").wait({"text": text, "kind": kind}, lambda: settled(kind, folder)):
        kind = kind.split(":")[0].replace(folder, short(folder)) if folder else kind.split(":")[0]
        error = NotAllowed(f"The user did not allow this: {kind}. Go on without it, or say what you need and why.")
        error.words = "not allowed: " + kind
        raise error


def guard(command, event=None, args=()):
    """Ask once for each kind, and for files once for each folder; raises NotAllowed when the answer is no. Returns
    what a program that may change files names.
    It runs inside the hook of `watch`, with the event that it saw."""
    command = typed(command, event, args)
    if event == "read":
        if private(command):
            need(KINDS[1][0], f"The agent wants to {KINDS[1][0]}: {command}")
        return
    files = event in ("open", "os.remove", "os.rmdir", "os.rename", "os.truncate", "os.mkdir", "shutil.rmtree",
                      "shutil.move")
    loud = "" if files else bare(command)
    for kind, pattern in KINDS:
        if kind.startswith("change your"):  # a path in quotes counts; a file that is there is asked about below
            hit = re.search(pattern, "> " * files + command) and not (files and os.path.lexists(command))
        else:
            hit = private(command) if kind.startswith("read") else re.search(pattern, loud)
        if hit:
            need(kind, f"The agent wants to {kind}: {command.strip()}")
    reader = lost(command, event, args)
    for kind, (text, folder) in questions(reader.found, command).items():
        need(kind, text, folder)
    made().update(reader.new)
    m.piece("watch").remember(reader.named)
    return None if files or m.piece("circle").harmless(command) else reader
