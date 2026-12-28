"""The command line."""
import os, re, signal, sys, time

ENDS = [getattr(signal, name) for name in ("SIGINT", "SIGTERM", "SIGHUP", "SIGBREAK") if hasattr(signal, name)]  # the last is of Windows
HELP = """mono                      open the screen
mono run "PROMPT"         do one task and print the reply
mono --resume [ID]        go on with the last session, or with ID (also with run)
mono --safe               ignore changed pieces and made tools
mono pieces               list all pieces
mono restore              list the copies of files that the agent has deleted or changed
mono restore TEXT         bring back those under this folder with TEXT in their name or path; nothing is overwritten
mono undo NAME            go back to the version before
mono remove NAME          remove a tool, or all changes of a shipped piece; mono undo NAME brings it back
"""


def run(prompt, resume):
    """One task without the screen: work on stderr, the reply on stdout. What programs write there goes into the chat."""
    import atexit, tempfile
    out, err, say, clean = m.s["tty_out"], os.dup(2), m.piece("main").say, m.piece("tail").clean
    log, m.s["log"] = tempfile.mkstemp(prefix="mono-")
    os.dup2(log, 1), os.dup2(log, 2), os.close(log)

    def forget():
        null = os.open(os.devnull, os.O_WRONLY)
        os.dup2(null, 1), os.dup2(null, 2), os.unlink(m.s["log"])  # Windows deletes no file that is open
    atexit.register(forget)
    agent = m.new_agent(resume)
    at = agent["saved"][0]
    m.send(prompt)
    while True:
        busy = agent["busy"]
        while at < len(agent["items"]):
            item = agent["items"][at]
            if busy and (item.get("running") is True or item.get("done") is False):
                break
            at += 1
            if item["kind"] == "text":
                say(out, clean(item["text"]).strip())
            elif item["kind"] == "notice":
                say(err, "! " + clean(item["text"]))
            elif item["kind"] == "try":
                say(err, clean(f"  {'' if item['ok'] else 'x '}{item['event']} {item['call'][:140]}  {item['result']}"))
        if not busy:
            return 1 if agent.get("failed") else 0
        time.sleep(0.03)


def say(fd, text):
    """Print a line on a private copy of a descriptor."""
    data = (text + "\n").encode("utf-8", "replace")
    while data:
        data = data[os.write(fd, data):]


def signals():
    """Let ctrl+c, SIGTERM and SIGHUP end the program once and quietly. While it closes, more of them change nothing;
    only when closing takes longer than five seconds does another one end it at once."""
    def end(number, _):
        now = time.monotonic()
        if not m.s["quit"]:
            m.s["quit"], m.s["closing"] = True, now
            raise SystemExit(128 + number)
        if now - m.s.setdefault("closing", now) > 5:
            m.term("close")
            os._exit(128 + number)
    for number in ENDS:
        signal.signal(number, end)


def shut():
    """Stop the work, let the turn save itself, end the programs."""
    m.s["quit"] = True
    m.s.setdefault("closing", time.monotonic())
    agent = m.s["agent"]
    if not agent:
        return
    with m.s["lock"]:
        agent["queue"].clear()
    for wait in (0, 3):  # both at once, as a closed window on Windows leaves less than five seconds; 3 is longer than attempt needs to give up
        for one in (m.s.get("user") or agent, agent):
            m.stop(one, wait)
    m.stop_programs()


def main():
    """Read the arguments and start what they ask for."""
    words, resume = [w for w in sys.argv[1:] if w != "--safe"], None
    if "--resume" in words:
        at = words.index("--resume")
        words.pop(at)
        resume = True
        if at < len(words) and ((m.s["home"] / "sessions" / (words[at] + ".jsonl")).exists()
                                or at == 0 and words[0] != "run" or re.fullmatch(r"\d{4,}-[\w-]+", words[at])):
            resume = words.pop(at)
    if words == ["--selfcheck"]:
        return m.selfcheck()
    if words == ["pieces"]:
        for row in m.pieces():
            mark = "yours" if row["made_by_agent"] else "changed" if row["changed"] else ""
            print(m.piece("tail").clean(f"{row['name']:<16} {mark:<8} {row['doc']}"))
        return 0
    try:
        signals()
        m.menu("hint")  # a stored one that does not fit any more is taken back now, not in the middle of the work
        old = "Your changed menu was for an older version and is put aside.", False
        m.s["pending"] = list(dict.fromkeys(old if one[0].startswith("The changed menu failed") else one for one in m.s["pending"]))
        if len(words) == 2 and words[0] in ("undo", "remove"):
            said = getattr(m, words[0])(words[1])
            print(m.piece("tail").clean(re.sub(r"m\.(\w+)\('(\w+)'\)", r"`mono \1 \2`", said)))  # what to type here
            return 0
        if words[:1] == ["restore"]:
            print(m.piece("tail").clean(m.kept(" ".join(words[1:]) or None)))
            return 0
        if len(words) > 1 and words[0] == "run":
            return run(" ".join(words[1:]), resume)
        if words:
            os.write(m.s["tty_out"], HELP.encode())
            return 0 if words[0] in ("-h", "--help") else 2
        m.new_agent(resume)
        m.tui()
        return 0
    except Exception as error:
        said = str(error)
        if not getattr(error, "expected", False):
            import traceback
            own = m.s.get("changed") or []
            said = traceback.format_exc(limit=-4) + (f"\nYour own {', '.join(own)} may not fit this version. mono --safe starts without, mono remove {own[0]} takes the shipped one."
                                                     if own else "\nmono --safe starts without changed pieces")
        os.write(m.s["tty_out"], f"\n{m.piece('tail').clean(said)}\n".encode("utf-8", "replace"))
        return 1
    finally:
        shut()
        for number in ENDS:
            signal.signal(number, signal.SIG_IGN)  # nothing is left to interrupt
