"""Notices when a turn goes in a circle: calls that bring no news are told once, and end the turn much later."""
import re

READS = ("ls cat head tail grep rg find wc pwd file stat echo which type sed awk diff tree du df ps date test cd "
         "sort uniq cut jq less printf true git-status git-diff git-log git-show").split()
TELL, END = 3, 20  # calls in a row that brought nothing new


def waits(text):
    """A text without how long it sleeps: longer waiting is still waiting."""
    return re.sub(r"(sleep[ (]+)[\d.]+", r"\1", text)


def programs(command):
    """The names of the programs in a command, with the subcommand of git."""
    out = []
    for part in re.split(r"&&|\|\||[;|\n]", command):
        found = [w for w in part.split() if not re.match(r"\w+=", w)]
        if found:
            name = found[0].rsplit("/", 1)[-1]
            out.append(f"{name}-{found[1]}" if name == "git" and len(found) > 1 else name)
    return out


def harmless(command):
    """True if a command only looks."""
    names = programs(command)
    return bool(names) and all(n in READS for n in names) and not re.search(r"(?<!2)>\s*[^&\s]|sed\s+-i", command)


def circle(agent, name, wanted, result):
    """Counts the calls in a row that are, with all they did and gave, like one of the last four. Returns what
    the model is told about it: once for each circle, at the end of the result."""
    item = next((item for item in reversed(agent["items"]) if item["kind"] == "try"), {})
    did = [f"{key}={re.sub('#.*', '', str(value))}" for key, value in wanted.items() if key != "note"]
    did += [f"{call['call']} {call['result']} {call['diff']}" for call in item.get("calls", [])]
    key = hash(waits("\n".join([name, *did])) + re.sub(r"<python [^>]*>| at 0x[0-9a-f]+", "", result))
    agent["stale"] = agent["stale"] + 1 if key in agent["last"] else 0
    agent["last"] = [*agent["last"][-3:], key]
    if agent["stale"] < TELL or key in agent["told"]:
        return ""
    agent["told"].update(agent["last"])
    return ("\n\n[from the harness] This is the same as before. Do not call it again unless something has changed: answer "
            "with what is known, or do something different. To wait, wait inside one call, in a loop with a time limit.")


def circles(agent):
    """Ends a turn that goes on in a circle, with only what is known for certain."""
    if agent["stale"] >= END and not agent["stop"]:
        agent["notes"].append(f"The turn was ended: the last {END} calls brought nothing new.")
        last = next(item for item in reversed(agent["items"]) if item["kind"] == "try")
        raise m.piece("model").fail(f"Stopped, because the last {END} calls brought nothing new. The last one was "
                                    f"{last['call']}: {last['result']}. Say how it should go on.")
