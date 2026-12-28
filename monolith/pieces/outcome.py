"""Says in a few plain words how something ended, and whether that was a failure."""
import re

BAD = re.compile(r"\s*(error\b[: ]|fatal\b[: ]|traceback \(most|panic:|abort(ed)?:|exception:"
                 r"|\w+(error|exception): |[\w./-]+: (error|fatal|command not found|no such file))", re.I)
PREFIXES = re.compile(r"^\s*((error|fatal|warning|exception|abort(ed)?|panic)\s*:|\[[^\]]*\]|"
                      r"(?=[\w-]*\d)[\w-]{4,20}:|\w+(Error|Exception|Refused|Made):)\s*", re.I)


def lines(text):
    return [line.strip() for line in str(text).splitlines() if re.search(r"\w", line)]


def plain(line, limit=200):
    """An error line without prefixes, ids and advice."""
    rows, kind = lines(line), re.match(r"(\w+)(Error|Exception): ", line)
    inner = [row[found.start():] for row in rows[1:] if (found := re.search(r"\b(ERROR|error|fatal|\w+Error): ", row))]
    line = (inner or (rows[-1:] if rows and rows[0].endswith(":") else rows[:1]) or [""])[-1]
    while (short := PREFIXES.sub("", line, count=1)) != line and short:
        line = short
    line = re.split(r"(?<=\w)[.;] +(?=[A-Z])", line)[0].rstrip(".")
    if kind and len(line) < 15 and " " not in line:
        line = f"{kind[1]}{kind[2]}: {line}"
    return line if len(line) <= limit else line[:limit - 1] + "…"


def bad_line(text):
    """The line that says it failed, although nothing else did."""
    found = lines(text)
    if found and BAD.match(found[-1]):
        return found[-1]
    return next((line for line in reversed(found[-8:]) if re.match(r"(ERROR|FATAL|fatal|error): ", line)), None)


def ended(code, text):
    """A program that failed: its exit code, and the line that says why."""
    shown = re.search(r"((?:^(?!At line:|\+ ).+\n)+)At line:\d+ char:\d+", str(text), re.M)  # PowerShell shows the place after the reason
    said = " ".join(shown[1].split()) if shown else bad_line(text) or (lines(text) or [""])[-1]
    return ": ".join([f"exit {code}"] * bool(code or not said) + [plain(said)] * bool(said))


def words(value):
    """What a value is, in a few words."""
    if isinstance(value, str):
        found = lines(value)
        return "" if not found else plain(found[-1]) if len(found) < 4 or len(found[-1]) < 60 else f"{len(found)} lines"
    if isinstance(value, (list, tuple, set, dict)) and len(repr(value)) > 60:
        return f"{len(value)} item" + "s" * (len(value) != 1)
    return "" if value is None else plain(repr(value))


def outcome(value, item=None):
    """(ok, words) for what a call returned; with a try, for all of it."""
    if hasattr(value, "returncode") and hasattr(value, "args"):
        said = "\n".join(str(part) for part in (value.stdout, value.stderr) if part)
        if value.returncode or bad_line(said):
            return False, ended(value.returncode, said)
        return True, words(said) or "done"
    if isinstance(value, dict):
        if value.get("ok", value.get("success", True)) is False or value.get("error"):
            return False, plain(str(value.get("error") or value.get("message") or "failed"))
    elif getattr(value, "ok", True) is False:
        return False, ended(getattr(value, "code", 1), value)
    elif isinstance(value, str) and not hasattr(value, "ok") and bad_line(value):
        return False, plain(bad_line(value))
    if item is None:
        return True, words(value)
    calls = item["calls"]
    failure = value is None or value is False or type(value) is int and value != 0  # such as r.ok or r.code at the end
    if failure and item["event"] == "ran" and calls and not calls[-1]["ok"]:
        return False, calls[-1]["result"]
    if value is None and item["event"] in ("made", "improved") and not calls:
        return True, f"version {item['version']}"
    if item["event"] != "ran" and value is not None:
        return True, words(value) or "done"
    if value is None and lines(item["output"]) and BAD.match(lines(item["output"])[-1]):
        return False, plain(lines(item["output"])[-1])
    return True, words(value) or words(item["output"]) or (calls[-1]["result"] if calls else "") or "done"
