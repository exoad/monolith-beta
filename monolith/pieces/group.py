"""Puts together what follows each other: the runs of one function under its name, and the same failure, said once."""
import collections


def name(one):
    """The function whose runs share one name; None for a tool of the agent, for an agent, and for making a tool."""
    found, bracket, _ = one["text"].partition("(")
    alone = one["of"].get("own") or one["agent"] or one["kids"] or one["of"].get("event") != "ran" or found in (m.s.get("tools") or ())
    return found if bracket and not alone else None


def failure(one):
    """Why it failed; nothing when it did not, or when the user ended it."""
    it = one["of"]
    said = "" if it.get("ok") or it.get("running") else str(it.get("result") or "")
    return "" if said.lower().startswith(("stopped", "not allowed")) else said


def aside(kind, it):
    """True for a thought or a quiet notice: it may stand between two runs of a group."""
    return kind in ("thought", "wait") or kind == "notice" and not it.get("error")


def group(parts):
    """parts: (kind, item or call, key) in order. Returns (kind, item, key, place, gap): place is "mid" or "last" for what
    stands under the name of its function, which is a part of its own; gap is the number of empty rows before it."""
    some = []
    for kind, it, key in parts:
        before = some[-1][1] if some and some[-1][0] == kind == "call" else None
        if before and name(it) and name(it) == name(before) and failure(it) and failure(it) == failure(before):
            some[-1] = kind, {**it, "id": before["id"], "same": [*before.get("same", [before]), it]}, some[-1][2]
        else:
            some.append((kind, it, key))
    out, i, last = [], 0, None
    while i < len(some):
        kind, it, key = some[i]
        mine, end = kind == "call" and name(it), i
        for j in range(i + 1, len(some) if mine else 0):
            if some[j][0] == "call" and name(some[j][1]) == mine:
                end = j
            elif not aside(*some[j][:2]):
                break
        beside = aside(kind, it)  # it belongs to the call above it; without one, to what comes next
        gap = int(last is not None and not (beside and last == "call") and not (last in ("calls", "first aside") and (beside or kind == "call")))
        if end > i:
            out.append(("name", mine, ("name", it["id"]), None, gap))
            out += [(*some[j], "last" if j == end else "mid", 0) for j in range(i, end + 1)]
        else:
            out.append((kind, it, key, None, gap))
        last = "first aside" if beside and last != "call" else kind
        i = end + 1
    return out


def inside(calls):
    """What a row says that stands for many calls: which functions, how many failed, how long it took."""
    names, e = collections.Counter(one["text"].partition("(")[0] for one in calls), m.piece("entry")
    bad, seconds = sum(bool(failure(one)) for one in calls), sum(one["of"].get("seconds") or 0 for one in calls)
    out = [[f"{len(calls)}", "number"], [" calls", "side"]]
    for found, count in names.most_common(3):
        out += [["  ", "side"], *([[str(count), "number"], [" ", "side"]] if len(names) > 1 < count else []), [found, "tool"]]
    return out + ([[f"  {bad} failed", "error"]] if bad else []) + ([["  " + e.span(seconds), "side"]] if seconds >= 1 else [])
