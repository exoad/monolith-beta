"""Decides what the user is asked about before it happens. It goes by the words of a command: no sandbox."""
import fnmatch, glob, os, re, shlex, subprocess, sys

KINDS = [
    ("install software", r"\b(pip3?|uv|pipx|conda|gem|cargo|brew|port|apt(-get)?|dnf|yum|zypper|apk|snap|flatpak|npm|pnpm|yarn)\s+(-\S+\s+)*"
     r"(install|i|add|upgrade|update|tap|reinstall)\b|\buv pip install|(curl|wget)\b[^|]*\|\s*(sudo\s+)?(ba|z)?sh\b"
     r"|\bpacman\s+-S(?![sil])|\bself-update\b|\b(yt-dlp|youtube-dl|gallery-dl)\s+(-U|--update)\s*$"),
    ("read browser cookies, passwords or keys", r"cookies-from-browser|/Cookies(?![.\w])|cookies\.sqlite|Login Data"
     r"|logins\.json|\bsecurity\s+(find|dump|export)|Keychains?/|(?<!\w)\.ssh(?!/(known_hosts|config|[\w.@-]*\.pub\b)|[\w.-])|\bid_(rsa|ed25519)(?!\w*\.pub\b)"
     r"|\.aws/credentials|\.netrc|\.config/gh/hosts|\bgh\s+auth\s+token|\bsecret-tool\s|/keyrings/"),
    ("use administrator rights", r"(^|[;&|\s])(sudo|su|doas)\s"),
    ("change what others use, or what nobody can bring back",
     r"\bgit\b[^;&|\n]*\spush\b[^;&|\n]*\s(-\w*[fd]\w*\b|--(force|mirror|delete|prune)|[+:]\w)"
     r"|\b(kubectl|helm|gh|aws|gcloud)(\s[^;&|\n]*)?\s((delete|terminate)(-\S+)?|uninstall|rb|s3 rm)(\s|$)"
     r"|\b(terraform|tofu)\s[^;&|\n]*\b(destroy|apply)\b|\brsync\s[^;&|\n]*--(del|remove)[^;&|\n]*\s[^\s/]+:"
     r"|\bmkfs|\bdiskutil\s+(\w+\s+)?(erase|partition|delete)|\bof=/dev/(r?disk|sd|nvme)"),
    ("change your shell or your scheduled jobs", r"(^|[;&|\s])crontab\b(?!\s+-l)|(>|\btee\s|\bsed\s+-i)[^;&|\n]*"
     r"[\s/~>]\.(zshrc|zprofile|zshenv|zlogin|bashrc|bash_profile|bash_login|profile)\b|(>|\bcp\s|\bmv\s)[^;&|\n]*/(LaunchAgents|systemd/user|\.config/autostart)/|\bsystemctl\s[^;&|\n]*\b(enable|disable|mask)\b"),
    ("leave a program running", r"(^|[;&|\s])(nohup|setsid|disown)\s|\s&\s"),
]
SECRET = re.compile(r"(?:^|\b(?:cat|bat|less|more|head|tail|grep|rg|sed|awk|source|base64|scp|curl)\s[^|;&>\n]*?|<\s*|(?:^|\s)\.\s+)"
                    r"(?P<path>[^\s'\"@=]*\.env(?:\.(?!example|sample|template)\w+)?)(?![\w.])")
CACHES = re.compile(r"/(__pycache__|\.cache|Library/Caches)/")
NUL = re.compile(r"(?i)(^|[\\/])nul:?$")  # no file, though Windows says that it is there in every folder; each sh() opens it
SAID = {"delete": "Delete", "overwrite": "Overwrite", "move": "Move away", "undo": "Throw away the unsaved work"}
UNTIL = {"message": "until your next message", "once": "for one step only", "chat": "for the whole chat"}
SHELLS = {"sh", "bash", "zsh", "dash", "ksh"}
VERBS = {**dict.fromkeys(("rm", "rmdir", "unlink", "trash", "shred", "srm"), "delete"), "truncate": "overwrite", "tee": "overwrite"}
BEFORE = set("if then else elif do while until ! { } done fi sudo doas env nice timeout nohup command exec time setsid export local declare".split())
DELETES = re.compile(r"\b(rm|rmdir|unlink|shred|srm|trash|truncate|mv|rmtree|removedirs|rmSync|unlinkSync)\b"
                     r"|\bos\.(remove|rename|replace)\b|(?<![.\w])remove\(|\.rename\(|shutil\.move|File\.delete|FileUtils")
RUN = r"\$\((?:[^()]|\([^()]*\))*+\)|`[^`]*`"  # the pieces of shell text
VAR = r"\$\{[^}]*\}|\$\w+|\$[@*#?$!-]"
PART = re.compile(rf"""'[^']*'|"(?:\\.|{RUN}|[^"\\])*+"|{RUN}|{VAR}|\\.""", re.S)
QUOTED = re.compile(rf"""{RUN}|{VAR}|\\["\\$`]""", re.S)
TOKEN = re.compile(rf"""#[^\n]*|(?P<op>\d*(?:<<<|<&|<>|<|>>|>&|>\||>)|&>>|&>|&&|\|\||\|&|;;|[;&|()\n])"""
                   rf"""|(?P<word>(?:{PART.pattern}|[^\s'"\\;&|()<>])++)""", re.S)
HERE = re.compile(r"(?<!<)<<-?[ \t]*(['\"\\]?)([\w.-]++)['\"]?([^\n]*)\n(.*?)^\t*\2[ \t]*$", re.S | re.M)


class NotAllowed(Exception):
    expected = True


def within(path, folder):
    path, folder = os.path.normcase(path), os.path.normcase(folder)  # on Windows C:/A is c:\\a
    return path == folder or path.startswith(folder.rstrip(os.sep) + os.sep)


def outside(path, follow):
    """True if a path is not the agent's to change: not in its folder, its temporary folder, or made by it.
    The store of the program is never, wherever it lies."""
    agent, real = getattr(m.s["local"], "agent", None) or m.s["agent"], os.path.realpath
    full = real(path) if follow else os.path.join(real(os.path.dirname(path)), os.path.basename(path))
    store, root = real(m.s["home"]), real(agent["cwd"])
    if within(full, store) or within(store, full):
        return True
    mine = [real(m.s["temp"])] if m.s.get("temp") else []
    if not within(real(os.path.expanduser("~")), root):  # started at home: all that the user owns is not one project
        mine.append(root)
    return not any(within(full, own) for own in (*mine, *m.s["agent"].get("made", ())))


def together(texts):
    """Several texts as one, the way a shell writes them: {a,b}; None if one is not known."""
    return None if None in texts or not texts else texts[0] if len(texts) == 1 else "{" + ",".join(texts) + "}"


def apart(text):
    found = re.search(r"\{([^{}]*,[^{}]*)\}", text)
    if not found or text.count("{") > 3:
        return [re.sub(r"\{[^{}]*(\.\.|,)[^{}]*\}", "*", text)]
    return [one for part in found[1].split(",") for one in apart(text[:found.start()] + part + text[found.end():])]


class Reader:
    """Goes through a command, word by word. found: what is lost outside the folder; named: the files it names, for
    the copies; deleted: those with all that is in them; new: what it makes outside; plain: its text without quotes."""

    def __init__(self, folder):
        self.vars, self.bodies, self.listed, self.plain = {**os.environ, "PWD": folder}, [], None, ""
        self.found, self.named, self.deleted, self.new, self.stashed = [], set(), set(), set(), False

    def full(self, text):
        return os.path.normpath(os.path.join(self.vars["PWD"] or "/", re.sub("^~(?=/|$)", self.vars.get("HOME", "/"), text)))

    def paths(self, text):
        out = []
        for one in apart(text):
            full = self.full(one)
            deep = "**" in full and not outside(full.partition("**")[0], True)
            out += sorted(glob.glob(full, recursive=deep, include_hidden=deep or m.s["windows"])) or [full] if re.search(r"[*?\[]", full) else [full]
        return out

    def judge(self, verb, text):
        """Something happens to a path of the command; without a verb it is only named."""
        if text is None or not self.vars["PWD"] and text[:1] != "~" and not os.path.isabs(text):
            self.found += [(verb, None)] if verb else []
        elif text and "\n" not in text:
            for path in self.paths(text):
                self.note(verb, os.path.realpath(path) if verb and text[-1] in "/\\" and os.path.islink(path) else path)  # link/ is what it points to

    def note(self, verb, path):
        if m.s["windows"] and NUL.search(path):
            return
        full = os.path.join(os.path.realpath(os.path.dirname(path)), os.path.basename(path))
        self.named.add(full)
        self.deleted.update([full] if verb == "delete" else [])
        if full.startswith("/dev/") or verb == "overwrite" and CACHES.search(full.replace(os.sep, "/")) or not outside(full, verb in ("overwrite", "undo")):
            return
        if os.path.lexists(full):
            self.found += [(verb, full)] if verb else []
        elif verb in ("", "overwrite") and "*" not in full:
            while os.path.dirname(full) != full and not os.path.isdir(os.path.dirname(full)):
                full = os.path.dirname(full)
            self.new.add(full)

    def value(self, word):
        """The text of a word. A part that is not known is *, and a word that begins with one is None."""
        def one(found):
            part = found[0]
            if part[0] == '"':
                return QUOTED.sub(one, part[1:-1])
            if part[0] in "'\\":
                return part[1:-1] if part[0] == "'" else part[1:]
            if part[0] == "`" or part[1] == "(":
                return self.output(part[1:-1].removeprefix("("))
            name, rest = re.match(r"\$\{?(\w*)([^}]*)", part).groups()
            known = self.vars.get(name)
            if known and re.match("%+[^%/]", rest):  # ${x%.wav}: some name in the same folder
                return re.sub(r"[^/,{}]+(?=[,}]|$)", "*", known)
            return "\0" if known is None or rest else known
        text = PART.sub(one, word)
        return None if text[:1] == "\0" or re.match(r"~\w", text) else text.replace("\0", "*")

    def output(self, script):
        """What $(script) stands for, as far as that can be told."""
        listed, name = self.inside(script), (re.findall(r"^\(|\w+", script) or [""])[0]
        known = {"(": "*", "date": "*", "basename": "*", "pwd": self.vars["PWD"], "mktemp": os.path.join(m.s.get("temp") or "/dev/null", "new")}
        return known.get(name, listed) or "\0"

    def inside(self, script):
        """Read what another shell runs; its folder and its variables end with it."""
        before = dict(self.vars), self.listed
        listed = self.read(script)
        self.vars, self.listed = before
        return listed

    def read(self, text):
        """Go through the commands of a shell text. Returns what the last one lists, as ls and find do."""
        def aside(found):
            self.bodies.append(found[4])
            return f"<<< \0{len(self.bodies) - 1} {found[3]}"
        words, files, target, stack, last, self.listed = [], [], "", [], None, None
        for found in TOKEN.finditer(HERE.sub(aside, text.replace("\\\n", " ")).strip() + "\n"):
            word, op = found["word"], found["op"]
            if word and target:
                files.append((target, word))
                target = ""
            elif word:
                words.append(word)
            elif op and set("<>") & set(op):
                target = op
            elif op:
                self.command(words, files)
                self.plain += f" {op} "
                words, files, last = [], [], self.listed
                self.listed = last if op in ("|", "|&") else None
                if op == "(":
                    stack.append(dict(self.vars))
                elif op == ")" and stack:
                    self.vars = stack.pop()
        return last

    def command(self, words, files):
        values, heres = [self.value(word) for word in words], []
        for op, word in files:
            if op == "<<<":
                heres.append(self.bodies[int(word[1:])] if word[0] == "\0" else self.value(word))
            elif "<" not in op and not re.fullmatch(r"\d+|-", word):
                self.judge("" if ">>" in op else "overwrite", self.value(word))
        for value, word in zip(values, words):  # the name of a program counts, quoted or not
            self.plain += (value or word if word is words[0] or words[0] == "ssh" else "''" if re.search("['\"]", word) else word) + " "
        while words and (values[0] in BEFORE or re.match(r"\w+=|-|\d+[smh]?$", words[0])):
            name, equals, rest = words.pop(0).partition("=")
            values.pop(0)
            if equals:
                self.vars[name] = self.value(rest)
        if words:
            self.program(os.path.basename(values[0] or ""), values[1:], heres)

    def program(self, name, args, heres):
        flags = " ".join(arg for arg in args if arg and arg[0] == "-")
        paths = [arg for arg in args if arg is None or arg[:1] != "-"]
        said = " ".join(arg or "?" for arg in args)
        if name == "for" and args:
            self.vars[args[0]] = together(args[2:])
        elif name == "read" and paths:
            self.vars[paths[-1]] = self.listed
        elif name in ("cd", "pushd", "popd"):
            folder = self.vars.get("OLDPWD") if name == "popd" or args == ["-"] else (paths or ["~"])[0]
            known = folder and (self.vars["PWD"] or folder[0] in "/~")
            self.vars.update(OLDPWD=self.vars["PWD"], PWD=self.paths(folder)[0] if known else None)
        elif name == "ls":
            self.listed = together(["*" if path and os.path.isdir(self.paths(path)[0]) else path for path in paths] or ["*"])
        elif name == "find":
            self.find(args)
        elif name in ("xargs", "parallel"):
            self.each(args, (re.search(r"-I ?(\S+)", said) or ["", "{}"])[1])
        elif name in VERBS and "-a" not in flags or name in ("sed", "perl") and re.search(r"(^| )-\w*i|--in-place", flags):
            for path in paths if name in VERBS else paths[1:]:
                self.judge(VERBS.get(name, "overwrite"), path)
        elif name in ("mv", "cp", "install", "rsync", "ln") and len(paths) > 1:
            self.onto(name, flags, *paths)
        elif name in ("curl", "wget", "sort", "dd"):
            for arg, after in zip(args, [*args[1:], ""]):
                if found := re.fullmatch(r"-\w*[oO]|--output(?:-document)?|(?:--output(?:-document)?|of)=(.*)", arg or ""):
                    self.judge("overwrite", found[1] or after)
        elif name in SHELLS or name == "eval":
            given = [said] if name == "eval" else [after for arg, after in zip(args, args[1:]) if re.fullmatch(r"-\w*c", arg or "")]
            for script in heres + given:
                self.judge("delete", None) if script in (None, "?") else self.inside(script)
        elif re.match(r"(python|perl|ruby|node|php)[\d.]*$", name) and DELETES.search(code := " ".join([said, *filter(None, heres)])):
            for text in "home()" not in code and re.findall(r"""['"]([^'"\n]+)['"]""", code) or [None]:
                self.judge("delete", text)
        elif name not in m.piece("circle").READS:
            if name == "git":
                self.git(args)
            for path in filter(None, paths):
                self.judge("", path)

    def git(self, args):
        """Unsaved work that git throws away: elsewhere always asked about, in the own folder only when there is some."""
        folder, args = ".", list(args)
        while args and (args[0] or "?")[0] == "-":
            folder = args[1] if args[0] == "-C" and args[1:] else folder
            args = args[2 if args[0] in ("-C", "-c", "--git-dir", "--work-tree") else 1:]
        verb, args = (args or [""])[0], [arg or "." for arg in args[1:]]  # what is not known may be everything
        short_ = "".join(arg[1:] for arg in args if re.match(r"-\w", arg))
        force, sub = "f" in short_ or "--force" in args, next((arg for arg in args if arg[0] != "-"), "")
        cut = args.index("--") if "--" in args else len(args)
        known = self.vars["PWD"] and os.path.isdir(self.paths(folder)[0]) and self.paths(folder)[0]
        there = lambda arg: arg[0] != "-" and (not known or arg[0] == ":" or glob.glob(os.path.join(known, arg)))
        paths = args[cut + 1:] or [arg for arg in args if there(arg)]
        source = verb == "restore" and re.search(r"(^| )(-s|--source)", " ".join(args)) or verb == "checkout" and cut < len(args) and cut and args[cut - 1][0] != "-"
        if verb == "stash":
            self.stashed = self.stashed or sub not in ("drop", "clear", "list", "show", "pop", "apply", "branch")
            ask = sub in ("drop", "clear") and (["status", "--porcelain"] if self.stashed else ["stash", "list"])
        elif verb == "clean":
            ask = force and "n" not in short_ and "--dry-run" not in args and ["clean", "-n", *args]
        elif verb == "reset" and "--hard" in args or verb in ("checkout", "switch") and (force or "--discard-changes" in args):
            ask, source = ["status", "--porcelain", "-uno"], True
        elif verb == "checkout" and not re.search("[bB]", short_) and paths or verb == "restore" and (not {"--staged", "-S"} & {*args} or {"--worktree", "-W"} & {*args}):
            ask = ["status", "--porcelain", "-uno", "--", *paths]
        else:
            ask, source = verb == "rm" and force and "--cached" not in args and ["status", "--porcelain", "-uno", "--", *paths], True
        if not ask:
            return
        if not known or outside(known, True):
            return self.judge("undo", folder if known else None)
        try:
            done = subprocess.run(["git", "--no-optional-locks", "-c", "core.fsmonitor=false", "-C", known, *ask], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                  timeout=10, process_group=None if m.s["windows"] else 0, creationflags=0x08000000 * m.s["windows"])
            rows = done.stdout.decode("utf-8", "replace").splitlines()
        except OSError:
            return
        except subprocess.TimeoutExpired:
            rows = ["?? "]
        if ask[0] == "status" and "-uno" in ask:  # a file that is only gone comes back; what is staged stays, unless it is taken from elsewhere
            rows = [row for row in rows if row[:2] not in (" D", "D ") and (source or row[1] != " ")]
        self.found += [("undo", known)] * bool(rows)

    def onto(self, name, flags, *paths):
        """The last path is where the others go: what has the same name there is overwritten."""
        *sources, target = paths
        if "--dry-run" in flags or name == "rsync" and re.search(r"(^| )-\w*n", flags):
            return
        for source in sources if name == "mv" or "--remove-source" in flags else ():
            self.judge("move", source)
        if "--del" in flags:
            return self.judge("delete", target and target + "/")
        if target is None or not os.path.isdir(self.paths(target)[0]):
            return self.judge("overwrite", target)
        for source in filter(None, sources):
            for path in self.paths(source + "*" if source[-1] == "/" else source):
                self.judge("overwrite", os.path.join(target, os.path.basename(path)))

    def find(self, args):
        """What find lists in the folder; elsewhere it cannot be told without looking through all of it."""
        first = next((i for i, arg in enumerate(args) if arg and arg[0] in "-(!"), len(args))
        names = [after for arg, after in zip(args, args[1:]) if arg in ("-name", "-iname") and not {"!", "-not"} & set(args)]
        roots = args[:first] or ["."]
        here = self.vars["PWD"] and None not in roots and not any(outside(path, True) for root in roots for path in self.paths(root))
        self.listed = together([f"{root}/**/{name}" for root in roots for name in names or ["*"]]) if here else None
        if "-delete" in args:
            self.judge("delete", self.listed)
        for i, arg in enumerate(args):
            if re.match("-(exec|ok)", arg or ""):
                self.each(args[i + 1:next((k for k in range(i, len(args)) if args[k] in (";", "+")), len(args))])

    def each(self, words, mark="{}"):
        """A program that find or xargs runs with what is listed."""
        while words and re.match(r"-|\d+$|" + re.escape(mark), words[0] or "?"):
            words = words[1:]
        if words and (self.listed or DELETES.search(" ".join(word or "?" for word in words))):
            words = words if any(mark in (word or "") for word in words) else [*words, mark]
            words = [None if not word or mark in word and not self.listed else word.replace(mark, self.listed or "") for word in words]
            self.program(os.path.basename(words[0] or ""), words[1:], [])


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


def look(command, event, args):
    """What a command or a call of Python does to files: a Reader that has gone through it."""
    folder = os.path.join(os.getcwd(), os.fsdecode(args[2])) if event == "subprocess.Popen" and args[2] else os.getcwd()
    reader = m.powershell(folder) if m.s["windows"] else Reader(folder)
    if event in ("os.remove", "os.rmdir", "shutil.rmtree"):
        reader.note("delete", path_at(*args[:2]))
    elif event in ("open", "os.truncate"):
        reader.note("overwrite", path_at(args[0], None))
    elif event == "os.mkdir":
        reader.note("", path_at(args[0], args[2]))
    elif event in ("os.rename", "shutil.move"):
        source, target = path_at(args[0], args[2] if len(args) > 2 else None), path_at(args[1], (*args, None, None)[3])
        reader.note("move", source)
        reader.note("overwrite", os.path.join(target, os.path.basename(source)) if event == "shutil.move" and os.path.isdir(target) else target)
        if reader.found and event == "shutil.move":
            reader.new.add(source)  # it is deleted next, after the same yes
    else:
        try:
            reader.read(command)
        except Exception:  # never in the way of a harmless command
            reader.found += [("delete", None)] if DELETES.search(command) else []
    return reader


def short(path):
    home = os.path.realpath(os.path.expanduser("~"))
    return "~" + path[len(home):] if home != "/" and within(path, home) else path


def questions(found, command):
    """One question for each kind of loss in each folder: {kind: (question, folder)}."""
    groups, out, store = {}, {}, os.path.realpath(m.s["home"])
    for verb, path in dict.fromkeys(found):
        whole = path and os.path.isdir(path) and not os.path.islink(path)
        groups.setdefault((verb, path if whole or not path else os.path.dirname(path), whole), []).append(path)
    for (verb, folder, whole), paths in groups.items():
        if folder is None:
            out[f"{verb} unknown files: {command}"] = f"{SAID[verb]} files? It cannot be told beforehand which ones: {command.strip()}", None
            continue
        thing = "" if whole else os.path.basename(paths[0]) + " " if len(paths) == 1 else f"{len(paths)} files "
        what = f"the folder {short(folder)} with everything in it?" if whole and verb != "undo" else f"{thing}in {short(folder)}?"
        own = within(os.path.realpath(folder), store) or within(store, os.path.realpath(folder))
        out[f"{verb} {'all of' if whole else 'in'} {folder}"] = f"{SAID[verb]} {what}" + " Monolith keeps its own chats and tools there." * own, folder
    return out


def private(text):
    """True for a command or a path that reads keys: Monolith's own, the known places, and a .env that is there. ls shows only names."""
    store, user, same = str(m.s["home"]), os.path.realpath(os.path.expanduser("~")), os.path.normcase
    if m.s["windows"]:
        text, store, user = (one.replace("\\", "/").lower() for one in (text, store, user))
    own = m.piece("powershell") if m.s["windows"] else m.piece("guard")
    text = re.sub(r"~(?=/)|(?i:\$\{?(HOME|env:userprofile)\b\}?|%userprofile%)", lambda _: user, re.sub(r"(^|[;&|\n]\s*)(?:ls|dir|gci|get-childitem)\s[^;&|\n<>$`]*", r"\1", text))
    if same(os.path.realpath(text.split("\0")[0])) == same(store + "/keys.json") or "keys.json" in text and same(os.path.realpath(".")) == same(store):
        return True
    names = lambda word: len(word.split("/")) == len(store.split("/")) + 1 and all(map(fnmatch.fnmatchcase, (store + "/keys.json").split("/"), word.split("/")))
    if any(names(word) for word in re.findall(r"[^\s'\";|&<>()]+", text)) or re.search(r"-i?name\s+['\"]?keys\S*(.|\n)*(\bxargs\b|-exec|-ok)|(\$\(|`|\bdone\b.*)(.|\n)*-i?name\s+['\"]?keys\.json", text):
        return True
    keys = rf"{re.escape(store)}(/\S*\*|.*keys\.json)|\b(grep|rg|cp|tar|zip|rsync|scp|copy|copy-item|sls|select-string|findstr|robocopy|compress-archive)\b[^;&|]*{re.escape(store)}/?['\"]?(\s|$)"
    found = own.SECRET.search(text)
    return bool(re.search(own.KINDS[1][1], text) or re.search(keys, text, re.S) or found and os.path.exists(found["path"]))


def settled(kind, folder):
    """An answer given before, also for a whole folder above: True, False or None."""
    verb, allowed = kind.split()[0], m.s["agent"]["allowed"]
    while folder and folder != os.path.dirname(folder):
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


def refuse(text, words):
    error = NotAllowed(text)
    error.words = words
    raise error


def need(kind, text, folder=None):
    """Go on only with a yes. It counts for this kind, and for files in this folder, as long as the user chose."""
    if own():
        return
    if sum(len(line) // 60 + 1 for line in text.splitlines()) > 10:  # nobody may allow what they cannot see whole
        refuse("Not run: this needs the user's permission, and it is too long to show it whole in the question. "
               "Do the part that needs permission in a short command of its own.", "not run: too long to ask about")
    why = " ".join(str(m.s["local"].item["note"]).split())[:200]
    text += f"\nThe agent's reason: {why}" * bool(why) + f"\nYes counts {UNTIL[until()]}, also for more of this{' in that folder' * bool(folder)}."
    if not m.piece("ask").wait({"text": text, "kind": kind}, lambda: settled(kind, folder)):
        kind = kind.split(": ")[0].replace(folder, short(folder)) if folder else kind.split(": ")[0]
        refuse(f"The user did not allow this: {kind}. Go on without it, or say what you need and why.", "not allowed: " + kind)


def guard(command, event=None, args=()):
    """Ask once for each kind, and for files once for each folder; raises NotAllowed when the answer is no. Returns
    what a program that may change files names. It runs inside the hook of `watch`, with the event that it saw."""
    if event == "read":
        if private(command):
            need(KINDS[1][0], f"The agent wants to {KINDS[1][0]}: {command}")
        return
    if event in ("subprocess.Popen", "os.exec", "os.posix_spawn") and not isinstance(args[1], (str, bytes)):
        argv = [os.fsdecode(part) for part in args[1] or []]
        shell = len(argv) > 2 and os.path.basename(argv[0]) in SHELLS and argv[1] == "-c"
        command = argv[2].removeprefix("set -o pipefail\n") if shell else shlex.join(argv)
    windows = m.s["windows"] and m.piece("powershell")
    command = windows.told(command) if windows else command
    files, reader = event == "open" or event in m.piece("watch").FILES, look(command, event, args)
    for kind, pattern in windows.KINDS if windows else KINDS:
        if kind.startswith("change your"):  # a path in quotes counts; a file that is there is asked about below
            hit = re.search(pattern, "> " * files + command) and not (files and os.path.lexists(command))
        else:
            hit = private(command) if kind.startswith("read") else re.search(pattern, reader.plain)
        if hit:
            need(kind, f"The agent wants to {kind}: {command.strip()}")
    for kind, (text, folder) in questions(reader.found, command).items():
        need(kind, text, folder)
    m.s["agent"].setdefault("made", set()).update(reader.new)
    m.piece("watch").remember(reader.named)
    return reader if reader.named and not files else None
