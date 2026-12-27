"""What is known about each tool from its uses: the last one that worked and the last that failed."""
import contextlib, inspect, itertools, json, re, time

NAMED = r"[\w-]*(?:password|passwd|passphrase|pwd|secret|token|credentials?|(?:api|access|private|auth|secret)[_-]?key)"
HIDDEN = [  # what looks like a key, a token or a password; the first group stays
    (r"()-----BEGIN[^-]*PRIVATE KEY-----.*", re.S),
    (r"(authorization[\"']?\s*[:=]\s*[\"']?(?:\w+\s+)?|\bbearer\s+)[^\s\"',]{6,}", re.I),
    (rf"(\b{NAMED}\\?[\"']?\s*[:=]\s*|--{NAMED}\s+)(?:\"[^\"]*\"?|'[^']*'?|[^\s\"',;&)}}\]]+)", re.I),
    (r"(://)[^/\s@]+@", 0),
    (r"()\b(?:(?:sk|pk|rk|hf|gh[a-z]|github_pat|glpat|xox[a-z])[-_]|AKIA|AIza|eyJ)[\w.-]{12,}", 0),
    (r"()(?<![\w/])(?:[0-9a-fA-F]{32,}|(?=\w*[a-z])(?=\w*[A-Z])(?=\w*\d\w*\d)[A-Za-z0-9]{20,})(?!\w)", 0)]


@contextlib.contextmanager
def alone():
    """Only one running program at a time changes the record."""
    try:
        import fcntl
    except ImportError:
        yield
        return
    with open(m.s["home"] / "tools.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def book(change=None):
    """The record of all tools: {name: {"worked": use, "failed": use}}."""
    path = m.s["home"] / "tools.json"

    def rows_now():
        try:
            rows = json.loads(path.read_text())
        except (OSError, ValueError):
            return {}
        return {name: row for name, row in rows.items() if isinstance(row, dict)} if isinstance(rows, dict) else {}
    if not change:
        return rows_now()
    path.parent.mkdir(parents=True, exist_ok=True)
    with m.s["lock"], alone():
        rows = rows_now()
        change(rows)
        m._write(path, json.dumps(rows, indent=1))
    return rows


def clean(text):
    for pattern, flags in HIDDEN:
        text = re.sub(pattern, r"\1…", text, flags=flags)
    for key in m.piece("model").stored().values():
        text = text.replace(str(key) or "\0", "…")
    return text


def use(name, args, kwargs):
    """What to note about a use, taken before it runs: (name, version, short call, texts that stay out)."""
    secret = lambda key: re.fullmatch(NAMED, key, re.I)
    names = [p.name for p in inspect.signature(m._function(name)).parameters.values() if p.kind is not p.VAR_POSITIONAL]
    given = list(itertools.zip_longest(names[:len(args)], args, fillvalue=""))
    hidden = [str(v) for k, v in [*given, *kwargs.items()] if secret(k) and len(str(v)) > 3]
    brief = lambda k, v: "…" if secret(k) else v[:300] if isinstance(v, (str, bytes, list, tuple)) else v
    call = clean(m.piece("attempt").written(name, [brief(*one) for one in given], {k: brief(k, v) for k, v in kwargs.items()}))
    return name, len(m.history(name)) + 1, call if len(call) <= 200 else call[:200] + "…", hidden


def ended(used, ok, reason, agent):
    """Note how a use ended. What the user stopped says nothing about the tool."""
    name, version, call, hidden = used
    if agent["stop"] or m.s["quit"] or not m.is_made(name):
        return
    for text in hidden:
        reason = reason.replace(text, "…")
    one = {"call": call, "version": version, "session": (m.s["agent"] or agent)["id"], "when": time.time()}
    book(lambda rows: rows.setdefault(name, {}).update(
        {"worked": one} if ok else {"failed": {**one, "reason": clean(reason)}}))


def proof():
    """{tool: a line for its description}, if its last use failed. An agent gets them once, when its chat starts."""
    rows, out = book(), {}
    for name in m.s["tools"]:
        try:
            worked, failed = rows[name].get("worked"), rows[name].get("failed")
            if failed and (not worked or failed["when"] > worked["when"]):
                out[name] = f"Last failure, version {failed['version']}: {failed['call']}: {failed['reason']}"
        except (KeyError, TypeError, AttributeError):
            pass  # nothing is known, or the record is damaged
    return out
