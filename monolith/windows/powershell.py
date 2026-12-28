"""Reads commands of PowerShell and cmd for `guard`, by their words, as its Reader does for other shells."""
import os, re

ANY = r"(^|[;&|{(\s])"  # where a command can begin
WEB, RUNS = r"\b(irm|iwr|curl|wget|downloadstring|invoke-(webrequest|restmethod))\b", r"\b(iex|invoke-expression)\b"
KINDS = [(kind, "(?im)" + pattern + "|" + more) for (kind, pattern), more in zip([*m.piece("guard").KINDS, ("change the registry", r"\breg(\.exe)?\s+(add|delete|import|restore|load)\b")], [
    ANY + r"((winget|choco|scoop)\s(\S+\s+)*?(install|upgrade|update|uninstall|import)|msiexec|(install|update)-(module|package|script|psresource)|wsl\s+--install)\b"
        rf"|{WEB}(.|\n)*{RUNS}|{RUNS}(.|\n)*{WEB}",
    r"\b(cmdkey|vaultcmd)\b|Microsoft/(Credentials|Protect|Vault)\b|/Network/Cookies|config/(SAM|SECURITY)\b",
    ANY + r"(runas|gsudo|takeown|icacls|bcdedit|diskpart|netsh|shutdown|(stop|restart)-computer|(set|add)-mppreference)(?![-\w.])|\s-verb\w*:?\s+runas\b|\bnet1?\s+(user|localgroup)\s+\S+\s+\S",
    ANY + r"(format|format-volume|clear-disk|vssadmin|cipher)\s",
    ANY + r"(schtasks\b(?!\s+/query)|(register|unregister|set|new)-scheduledtask|setx\b|set-executionpolicy|(new|set|remove)-service|sc\.exe\s+(create|config|delete)\b)"
        r"|(>|content\s|\b(copy|cp|mv|move|sc|ac|copy-item|move-item)\s)[^;&|\n]*(\$profile\b|profile\.ps1\b|Start Menu.*Startup)",
    ANY + r"(start-process|saps|start)(?=\s)(?![^;|\n]*\s-wait\b)",
    ANY + r"(regedit|(new|set|remove|rename|clear)-itemproperty)\b|\b(ri|rm|del|sp|ni|si|(remove|set|new|rename|clear|move)-item)\s[^;&|\n]*\b(hk(lm|cu|cr|u|cc):|registry::)"])]
SECRET = re.compile(r"(?i)(?:^|\b(?:cat|gc|get-content|type|more|select-string|sls|findstr|curl|cp|copy|copy-item)(?:\.exe)?\s[^|;&>\n]*?)(?P<path>[^\s'\"@=]*\.env(?:\.(?!example|sample|template)\w+)?)(?![\w.])")
VERBS = {**dict.fromkeys("remove-item ri rm rmdir del erase rd clear-recyclebin".split(), "delete"),
         **dict.fromkeys("set-content sc out-file tee tee-object clear-content clc export-csv".split(), "overwrite")}
ONTO = {**dict.fromkeys("move-item mi move mv".split(), "mv"), **dict.fromkeys("copy-item cpi cp copy xcopy robocopy".split(), "cp"), **dict.fromkeys("rename-item rni ren".split(), "ren")}
READS = re.compile(r"(get|select|test|measure|compare|group|format|convertto|convertfrom|write|resolve|split)-|out-(string|null|host)$|(type|gc|cat|echo|findstr|where|more|sls|fc|tree)$")
LISTS, PASSES = set("get-childitem gci ls dir get-item gi resolve-path".split()), set("where-object where ? sort-object sort select-object select".split())
BEFORE = {".", "&", "@", "if", "else", "elseif", "return", "do", "while", "try", "finally", "catch", "call", "until"}
OPTION = re.compile(r"-\w|[\u2013\u2014]|/[a-z?]{1,5}(:|$)", re.I)
UNSEEN = re.compile(r"(\.|::)(delete|moveto|deletefile|deletefolder)\s*\(|\s-e(c|n\w*)?\s+[\w+/=]{12}|scriptblock\]::create", re.I)
RUN = r"""[$@]?\((?:[^()'"]|'[^']*'|"[^"]*"|\((?:[^()]|\([^()]*\))*\))*\)"""
VAR = r"\$\{?(?:env:)?\w+\}?(?:\.\w+\b(?!\())*|%%?\w+%?"
TOKEN = re.compile(rf"""`\r?\n|\#[^\n]*|<\#.*?\#>|(?P<op>\d?>>?|&&|\|\||[;|&{{}},\n])|(?P<word>(?:'[^']*'|"(?:`.|[^"`])*"|{RUN}|`.|[^\s;|&{{}},'"`>])+)""", re.S)
PART = re.compile(rf"""'([^']*)'|"((?:`.|[^"`])*)"|({RUN})|({VAR})|`(.)""", re.S | re.I)
INNER = re.compile(r"((?!))?((?!))?(?:(\$\((?:[^()]|\([^()]*\))*\))|(\$\{?(?:env:)?\w+\}?)|`(.))", re.S | re.I)  # the same in double quotes


def told(line):
    """A command line as the user should see it: only the command, if a shell was started for it."""
    own = m.piece("programs")
    if own.AFTER in line:  # quotes in it were given a stroke, and strokes before a quote another one
        text = line[line.index(own.BEFORE) + len(own.BEFORE):line.rindex(own.AFTER)].replace(own.PLAIN, "").replace(own.STOP, "$ErrorActionPreference = 'Stop'")
        return re.sub(r'(\\+)"', lambda found: "\\" * (len(found[1]) // 2) + '"', text)
    return re.sub(r'(?i)^"?\S*\\cmd(\.exe)?"?\s+/c\s+"(.*)"$', r"\2", line, flags=re.S)


def powershell(folder):
    """A Reader for this system."""
    guard = m.piece("guard")

    class Reader(guard.Reader):
        def full(self, text):
            return os.path.normpath(os.path.join(self.vars["PWD"] or "\\", re.sub(r"^~(?=[\\/]|$)", lambda _: self.vars["home"], text.removeprefix("\\\\?\\"))))

        def judge(self, verb, text):
            for one in guard.apart(text) if text else [text]:
                if not one or not guard.NUL.search(one) and not re.match(r"(?i)(env|function|alias|variable|hk\w\w|registry):", one):  # no file; the registry is a kind of its own
                    super().judge(verb, None if one and re.match(r"\w:(?![\\/])|[\\/]{2}\.", one) else one)  # C:x depends on more than its words

        def value(self, word):
            """As in guard: what is not known is *, and None at the beginning."""
            def one(found):
                plain, double, script, name, mark = found.groups()
                if double is not None:
                    return INNER.sub(one, double)
                if script:
                    return self.output(script.lstrip("$@")[1:-1]) or "\0"
                if name:
                    known = re.sub(r"(?i)env:|[${}%]|\.(fullname|name|path)$", "", name).lower()
                    return self.vars.get("PWD" if known == "pwd" else known) or "\0"
                return plain or mark or ""
            text = PART.sub(one, re.sub(r"(?i)(?<=\))(\.(full)?name|\[\d+\])$", "", word))
            return None if text[:1] == "\0" or re.match(r"[@\[]\w+\]?$", text) else text.replace("\0", "*")

        def output(self, script):
            """What ( ... ) gives: a path that is put together, a list of texts, or what a command lists."""
            listed, words = self.inside(script), [self.value(found["word"]) for found in TOKEN.finditer(script) if found["word"]]
            if re.match(r"(?i)\s*join-path\s", script):
                return None if None in words else os.path.join(*[word for word in words[1:] if word[:1] != "-"])
            if re.match(r"\s*['\"$]", script):
                return None if "+" in script else guard.together(words)
            return self.vars["PWD"] if re.match(r"(?i)\s*(pwd|get-location)\b", script) else listed

        def read(self, text):
            """Go through the commands of a text; each stands on a row of its own in plain. Returns what the last one lists."""
            if UNSEEN.search(text):
                self.found.append(("delete", None))
            text = re.sub(r"&\s*(?=['\"$(])", "& call ", text)  # it names a program there
            text = re.sub(r"(?i)[*\d]?>\s*(&\d|\$null\b|nul\b)|\bif\s+(not\s+)?exist\s+\S+", " ", text)
            words, files, target, stack, last, self.listed = [], [], "", [], None, None
            for found in TOKEN.finditer(text.strip() + "\n"):
                word, op = found["word"], found["op"]
                if word and target:
                    files.append((target, word))
                    target = ""
                elif word:
                    words.append(word)
                elif op and ">" in op:
                    target = op
                elif op and op != ",":
                    before = self.listed
                    self.command(words, files)
                    self.plain += " & \n" if op == "&" and words and re.match(r"\s*(;|\n|$)", (text.strip() + "\n")[found.end():]) else "\n"
                    if op == "{":  # code for each of what came in
                        stack.append(self.listed if words and words[0].lower() in PASSES | {"%", "foreach-object", "foreach"} else None)
                        self.vars["_"] = before
                    elif op == "}":
                        self.listed = stack.pop() if stack else None
                    words, files, last = [], [], self.listed
                    self.listed = last if op in "|{}" else None
            return last

        def command(self, words, files):
            for op, word in files:
                self.judge("" if ">>" in op else "overwrite", self.value(word))
            called = words[:1] == ["call"]
            while words and (words[0].lower() in BEFORE or words[0].lower().startswith("param(")):
                words = words[1:]
            if words and (loop := re.fullmatch(r"(?is)(?:foreach)?\(\s*\$(\w+)\s+in\s+(.*)\)", "".join(words[:2]) if words[0].lower() == "foreach" else words[0])):
                self.vars[loop[1].lower()] = self.output(loop[2])
            elif words and (given := re.fullmatch(r"(?:\[\w+\])?\$((?:env:)?\w+)(=(.*))?", words[0], re.S)) and (given[2] or words[1:2] == ["="]):
                rest = [given[3]] * bool(given[3]) + words[1 + (not given[2]):]
                self.vars[given[1].lower().removeprefix("env:")] = self.output(" ".join(rest))
            elif words:
                values = [self.value(word) for word in words]
                name = re.sub(r"\.(exe|cmd|bat|com)$", "", re.split(r"[\\/]", values[0] or words[0])[-1].lower().lstrip("@"))
                if glued := re.match(r"(del|erase|rd|rmdir|cd|copy|move)([/.\\].*)", words[0], re.I):  # cmd needs no space there
                    name, values = glued[1].lower(), [glued[1], glued[2], *values[1:]]
                self.plain += " ".join([name, *("''" if re.search(r"^['\"].*\s", word, re.S) else value or word for value, word in zip(values[1:], words[1:]))])
                if words[0][0] in "$('\"" and not called:
                    self.listed = self.value(words[0]) if len(words) == 1 else None  # a value, for what comes behind the |
                else:
                    self.program(name, values[1:], [])

        def program(self, name, args, heres):
            option = lambda *names: next((after for arg, after in zip(args, args[1:]) if arg and arg.lower().startswith(names)), None)
            flags = " ".join(arg.lower() for arg in args if arg and OPTION.match(arg))
            goal, names = option("-dest", "-outf"), option("-filter", "-include")
            paths = [arg for arg in args if arg is None or not OPTION.match(arg) and arg not in (goal, names, option("-errora", "-ea", "-enc"))]
            if "-whatif" in flags.split():
                return
            if name in LISTS:
                deep = ["**"] if re.search(r"(^| )-r", flags) else []
                self.listed = guard.together([None if path is None else path if name in ("get-item", "gi", "resolve-path") or not os.path.isdir(self.full(path))
                                              else os.path.join(path, *deep, names or "*") for path in paths or ["."]])
            elif name in VERBS:
                for path in (paths if VERBS[name] == "delete" else paths[:1]) or [self.listed] * (VERBS[name] == "delete"):
                    self.judge(VERBS[name], path)
            elif name in ONTO:
                sources, target = (paths or [self.listed], goal) if goal else (paths[:-1], paths[-1]) if len(paths) > 1 else (paths or [self.listed], ".")
                if ONTO[name] == "ren":
                    return self.judge("move", paths[0] if paths else self.listed)
                self.onto(ONTO[name], "--del" if re.search("/(mir|purge)", flags) else "", *sources, target)
            elif name in ("cd", "chdir", "sl", "set-location", "pushd", "push-location", "popd", "pop-location"):
                super().program("popd" if name[:3] == "pop" else "cd", [path and re.sub(r"^\w:$", r"\g<0>\\", path) for path in paths], [])
            elif name in ("cmd", "powershell", "pwsh", "iex", "invoke-expression"):
                start = next((i + 1 for i, arg in enumerate(args) if re.fullmatch(r"(?i)[-/](c|k|command)", arg or "")), None)
                given = args[start:] if start else paths or [self.listed] * (name[0] == "i")
                self.plain += "\n"
                self.judge("delete", None) if None in given and name[0] == "i" else self.inside(" ".join(arg or "$" for arg in given))
            elif goal:
                self.judge("overwrite", goal)  # what is fetched or unpacked
            elif name in ("wsl", "bash") and guard.DELETES.search(" ".join(arg or "?" for arg in args)):
                self.judge("delete", None)
            elif not READS.match(name) and name not in PASSES | {"%", "foreach-object", "", "param", "function", "using"}:
                super().program(name, args, heres)

    reader = Reader(folder)
    reader.vars = {**{name.lower(): value for name, value in os.environ.items()}, "PWD": folder, "home": os.path.expanduser("~")}
    return reader
