"""What came out of a call, on one row: 3 lines, song.m4a, +12 -3, or `failed:` and why."""
import os
import re


def held(it):
    """True for a run that the program itself held back. That is between it and the model."""
    return not it.get("running") and not it.get("ok") and str(it.get("result") or "").strip(" .").endswith("not run")


def lines(text):
    return [x.strip() for x in m.piece("tail").CODES.sub("", str(text or "")).replace("\r", "\n").split("\n") if x.strip()]


def many(count, word):
    return f"{count} {word}{'' if count == 1 else 's'}"


def output(it):
    """All that a call gave: what it printed, else what the calls inside it gave."""
    said = str(it.get("output") or "").strip("\n")
    said = said if said.strip() else "\n".join(str(c.get("output") or "").strip("\n") for c in it.get("calls") or [] if c.get("output"))
    return m.piece("short").round_off(said)


def failed(result, text):
    """How it failed: the word, then the reason. The row cuts it to its width."""
    if result.lower().startswith("stopped") or "Stopped by the user" in text[-90:]:
        return "stopped"
    if result.startswith("not allowed") or result == "crashed":  # the user's own no, and what ended the program
        return result
    result = re.sub(r" \(<python [^>]*>, (line \d+)\)", r" in \1", result)
    return "failed: " + (result or m.piece("outcome").plain(text) or "it gave no reason")


def shape(it):
    """The structure that a call gave back; from an old chat, or when it was only printed, what its one line tells."""
    calls, text = it.get("calls") or [], output(it)
    found = it.get("shape") or (calls[0].get("shape") if len(calls) == 1 and not str(it.get("output") or "").strip() else None)
    if found and (found["count"] is not None or len(lines(text)) < 2):
        return found
    said = lines(text)
    if len(said) == 1 and said[0][:1] in tuple("[{(") and said[0][-1:] in tuple("]})"):
        read = m.piece("shape").read(said[0])
        return {**m.shape(read[0]), "rows": []} if read else None
    return None


def worked(it, result, text):
    changes = [d for d in [it.get("diff"), *(c.get("diff") for c in it.get("calls") or [])] if d]
    if changes:
        return f"+{sum(d['add'] for d in changes)} -{sum(d['del'] for d in changes)}"
    found = shape(it)
    if found and (it.get("event") == "used" or len(lines(text)) < 2):
        return m.piece("shape").words(found)
    if 1 < len(lines(text)) < 6 and result and result == m.piece("outcome").plain(lines(text)[-1]):
        return result  # of a few lines the last one says more than their number
    if len(lines(text)) > 1:
        if not re.search(r"^\.\.\. \d+ characters left out \.\.\.$", text, re.M):
            return many(len(text.strip("\n").split("\n")), "line")
        said = [it] if str(it.get("output") or "").strip() else it.get("calls") or []
        count = sum(x.get("lines") or 0 for x in said)
        return (many(count, "line") if count else "many lines") + ", the middle was left out"
    value = (lines(text) or ["" if re.fullmatch(r"done|version \d+", result) else result])[0]
    if re.fullmatch(r"(?:(?:~|\.{0,2})?/[^\n]*|[^\s/]+(?:/[^\s/]+)+)\.\w{1,5}", value):
        return os.path.basename(value)  # a path: the name of the file says it
    return re.sub(r"^(\w+ is live);.*", r"\1", value)  # the rest is for the model


def mention(it):
    """(words, token); no words when nothing came back."""
    result, text = m.piece("short").round_off(" ".join(str(it.get("result") or "").split())), output(it)
    if it.get("writing"):
        return "writing", "warn"
    if it.get("running"):
        latest = str(it.get("latest") or "") or (lines(text) or [""])[-1]
        part = re.findall(r"\d+(?:\.\d+)?%", latest)
        return "running" + (" " + part[-1] if part else ""), "warn"
    if not it.get("ok"):
        words = failed(result, text)
        quiet = words == "stopped" or words.startswith("not allowed")  # what the user did is not a failure
        return words, "soft" if quiet else "error bold"  # bold, so that color is not the only sign
    return worked(it, result, text), "soft"


def tint(words, token):
    """The words in their colors: counts, names of files, changes, data."""
    if token == "warn" and words.split()[0] in ("running", "writing"):
        return [[words[:7], "shimmer warn"], [words[7:], "warn"]]
    if token != "soft" or not words:
        return [[words, token]]
    found = re.fullmatch(r"(\+\d+)(?: (-\d+))?", words)
    if found:
        return [[found[1], "add"]] + ([[" ", token], [found[2], "error"]] if found[2] else [])
    if re.search(r"^[^\s\d{\[(][^{\[(]*\.[A-Za-z]\w{1,4}$", words):
        return [[words, "input"]]
    return m.highlight(words, "python" if words[0] in "{[('\"" else "output", "text")
