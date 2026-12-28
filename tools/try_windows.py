r"""Tries Monolith on a real Windows: python tools\try_windows.py, in Windows Terminal; with --screen only the part with you, with --failed only what was
red in the monolith-windows.txt that lies there. First the tests, some minutes without you; then two
minutes with you: a few keys, a paste, a click, another window size. No model and no network. Your own settings and chats are not touched;
the clipboard gets two words. It writes monolith-windows.txt, without names and paths, to send back."""
import contextlib, ctypes, faulthandler, os, platform, re, subprocess, sys, tempfile, time, traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WINDOWS = os.name == "nt"
CI = "--ci" in sys.argv or "MONOLITH_CI" in os.environ
LIMIT, QUIET_FOR = 300 if CI else 90, 30  # seconds for a test file, and for a part that shows no progress
SLOW = {"walk": ("test_walk_every_piece", max(LIMIT, 180)), "settings": ("test_settings_are_never_lost", max(LIMIT, 180))}  # each as long as many others
USER = Path(os.environ.setdefault("MONOLITH_TRY_HOME", str(Path.home())))  # the parts get an empty home folder instead
FILES = ["windows", "input", "content", "visible", "look", "calls", "circles", "user", "update", "format", "faults 1/2", "faults 2/2", "kept", *(f"core {i}/5" for i in range(1, 6)), "core walk", "core settings"]
FILES += [] if WINDOWS or not CI else ["close", "crash", "splash", "setup"]  # they drive a Unix terminal
TEMP = os.environ.get("MONOLITH_TRY") or tempfile.mkdtemp(prefix="monolith-try-")  # for all that is written on the way
REPORT = Path("monolith-windows.txt").resolve()
BASH = re.compile(r"/bin/|pty\.|SIGKILL|symlink|printf|rm -|\bmv |\btouch |2>&1|mktemp|\bsleep \d|'sleep'|/dev/|/etc/|python3|&& |chmod|piece\(.term.\)|select\.|HOME=|st_birthtime|\bcp |\| head")
KEYS = [("the letter a", ("text", "a")), ("Enter", ("key", "enter")), ("Shift + Enter", ("key", "shift+enter"), ("key", "alt+enter")), ("Esc", ("key", "esc")),
        ("arrow up", ("key", "up")), ("Ctrl + arrow left", ("key", "ctrl+left")), ("Backspace", ("key", "backspace")),
        ("Ctrl + Backspace", ("key", "ctrl+backspace"), ("key", "ctrl+w")), ("Ctrl + C", ("key", "ctrl+c"))]  # what some terminals send instead does the same in the text box
ASKS = [r"Remove-Item C:\Windows\win.ini", r"del $env:SystemRoot\win.ini", r"rm -Recurse -Force ~", r"cmd /c del C:\Windows\win.ini", r"cd C:\Windows; rm win.ini",
        r"Get-ChildItem C:\Windows | Remove-Item", r"'x' > C:\Windows\win.ini", r"Move-Item C:\Windows\win.ini .", "iex $x", "winget install x",
        r"reg add HKCU\Software\x", "Start-Process cmd -Verb RunAs", r"Get-Content ~\.ssh\id_rsa"]
QUIET = ["Get-ChildItem", "git status", "Remove-Item this-file-is-not-there.txt", "python --version", "Write-Output 'Remove-Item x'"]


def clean(text):
    """Without the names of the user and the computer, and without paths."""
    text = str(text)
    for path, name in ((ROOT, "<repo>"), (Path(tempfile.gettempdir()).resolve(), "<temp>"), (USER, "~")):
        for form in {str(path), str(path).replace("\\", "\\\\"), str(path).replace("\\", "/")}:
            text = re.sub(re.escape(form), lambda _: name, text, flags=re.I)
    for name in ("USERNAME", "USER", "COMPUTERNAME", "USERDOMAIN"):
        if len(os.environ.get(name, "")) > 2:  # as a whole word; it may be a common one, such as in ERROR: test_a
            text = re.sub(rf"(?<![\w.]){re.escape(os.environ[name])}(?!\w|: )", "<name>", text)
    return re.sub(r"(?i)\b[a-z]:[\\/]+(?!windows\b)[^\s'\"<>|]*|/(Users|home)/[^\s'\"]*", "<path>", text)


def note(text):
    """A row for the report, written at once, so that nothing is lost whatever comes. It also counts as progress."""
    with open(REPORT, "a", encoding="utf-8") as file:
        file.write(clean(text) + "\n")


def alive():
    """Called at each step of a part: when the next one does not come, it writes where all threads stand, and ends."""
    faulthandler.dump_traceback_later(QUIET_FOR, exit=True, file=alive.file)


def limit(which):
    return SLOW.get(which.partition(" ")[2], ("", LIMIT))[1]


def tests(which):
    """Run one test file, or a share of it, without the tests that speak bash."""
    import inspect, unittest
    faulthandler.dump_traceback_later(limit(which) - 5, exit=True)  # says where it stands, then ends itself
    sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
    name, _, share = which.partition(" ")
    module, chosen = __import__("test_" + name), []
    for suite in unittest.defaultTestLoader.loadTestsFromModule(module):
        for test in suite:
            if name in ("windows", "input", "content", "visible") or CI and not WINDOWS or not BASH.search(inspect.getsource(getattr(test, test._testMethodName))):
                chosen.append(test)
    if share in SLOW or share[:1] == "=":
        chosen = [test for test in chosen if test._testMethodName in (SLOW[share][:1] if share in SLOW else share[1:].split(","))]
    elif share:
        chosen = [test for test in chosen if test._testMethodName not in [one for one, _ in SLOW.values()]][int(share[0]) - 1::int(share[-1])]
    return not unittest.TextTestRunner(verbosity=2).run(unittest.TestSuite(chosen)).wasSuccessful()


def start(words, out, seen=False):
    """This script once more, for one part. Only the screen part gets the console of the user; the others an invisible one."""
    apart = {} if seen else {"stdin": subprocess.DEVNULL, "stdout": out, "stderr": out, **({"creationflags": 0x08000000} if WINDOWS else {"start_new_session": True})}
    env = {name: value for name, value in os.environ.items() if name != "MONOLITH_HOME"}
    return subprocess.Popen([sys.executable, "-X", "utf8", __file__, *words], env={**env, "MONOLITH_HOME": tempfile.mkdtemp(prefix="try-", dir=TEMP), "USERPROFILE": tempfile.mkdtemp(prefix="home-", dir=TEMP), "PYTHONDONTWRITEBYTECODE": "1"}, **apart)


def end(process):
    """End it with all that it started; what it wrote is in a file, so nothing here waits for a pipe that others hold open."""
    with contextlib.suppress(OSError, subprocess.SubprocessError):  # it may have ended just now
        if WINDOWS:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)
        elif process.poll() is None:
            os.killpg(process.pid, 9) if os.getpgid(process.pid) == process.pid else process.kill()
        process.wait(10)


def result(name, code, text):
    """Into the report: how a file ended, and for each failure the last rows."""
    text = text.replace("\r\n", "\n")
    ran, parts = re.search(r"^Ran (\d+) test.*", text, re.M), re.split(r"^={60,}\n", text, flags=re.M)[1:]
    short = "good" if code == 0 else f"{len(parts)} failed" if parts else "cut off"
    good = len(re.findall(r"\.\.\. ok$", text, re.M))
    note(f"{'ok  ' if code == 0 else 'NOT '} tests {name}: {ran[0] if ran else f'{good} were good, then ' + ('it broke off' if code == 1 and 'Timeout (' not in text else 'it did not end')}, {len(parts)} failed, code {code}")
    if not ran:
        running = re.findall(r"^(test_\w+) .*\.\.\. (?!ok$)", text, re.M)
        note(f"     while running {running[-1] if running else 'nothing yet'}\n     " + "\n     ".join(text.strip().splitlines()[-45:]))
    for part in parts[:40]:
        rows = re.split(r"^-{60,}\nRan ", part, flags=re.M)[0].strip().splitlines()
        note("     " + "\n     ".join(rows[:2] + rows[2:][-14:]))
    return short


def all_tests(files):
    """At most four at a time, each at most LIMIT seconds, with one row that shows that it goes on. Ctrl+C leaves the rest out."""
    left, running, done, many, begun = list(files), {}, 0, len(files), time.monotonic()
    try:
        while left or running:
            while left and len(running) < 4:
                name, out = left.pop(0), open(os.path.join(TEMP, f"out{len(left)}"), "w+b")
                running[name] = start(["--tests", name], out), out, time.monotonic()
            for name, (process, out, since) in list(running.items()):
                late = time.monotonic() - since > limit(name)
                if process.poll() is None and not late:
                    continue
                if late:
                    end(process)
                out.seek(0)
                short, done = result(name, process.returncode, out.read().decode("utf-8", "replace")), done + 1
                out.close()
                del running[name]
                print(f"\r{'':<78}\r  {name}: {short}", flush=True)
            clock = int(time.monotonic() - begun)
            print(f"\r{f'  tests: {done} of {many} done, {clock // 60} min {clock % 60:02d} s, running: ' + ', '.join(running):<78.78}", end="", flush=True)
            time.sleep(0.5)
    except KeyboardInterrupt:
        note(f"NOT  the user ended the tests; left out: {[*running, *left]}")
        [end(process) for process, _, _ in running.values()]
    print()


def tops():
    """What lies right on each disk that the tests can reach by accident, as with /name on Windows."""
    return {os.path.join(top, name) for top in {ROOT.anchor, Path(TEMP).anchor, USER.anchor} for name in os.listdir(top)}


def boot(home):
    sys.argv = ["mono", "run"]
    path = ROOT / "monolith/pieces/loader.py"
    m = type("M", (), {})()
    m.s = {"home": Path(home).resolve(), "shipped": path.parent}
    exec(compile(path.read_text("utf-8"), str(path), "exec"), space := {"m": m})
    space["loader"](m)
    m.s["ui"] = {}
    return m


def ask(m, title, text, wanted, seconds=20):
    """Show one request, wait for what comes, and note it: wanted(events) says when it is enough."""
    alive()
    m.term("write", f"\x1b[0m\x1b[2J\x1b[2;3H\x1b[1m{title}\x1b[0m\x1b[4;3H{text}\x1b[6;3H\x1b[2mIf nothing happens, wait {seconds} seconds.\x1b[0m")
    rest, raw, events, until = b"", b"", [], time.monotonic() + seconds
    while time.monotonic() < until and not wanted(events):
        data = m.term("read", 0.05)
        raw += data
        found, rest = m.keys(rest + data, bool(rest) and not data)
        events += [one for one in found if one[0] not in ("move", "focus")]
        if ("key", "ctrl+c") in events and not wanted([("key", "ctrl+c")]):
            raise KeyboardInterrupt
    good = bool(wanted(events))
    note(f"{'ok  ' if good else 'NOT '} {text}: {events[:12]} raw {raw[:160]!r}")
    m.term("write", f"\x1b[8;3H{'good' if good else 'that did not come'}")
    time.sleep(0.4)


def screen(m):
    """The real screen with a short chat, then the requests."""
    m.s["agent"]["items"] += [{"n": 1, "kind": "user", "text": "This page stays for 4 seconds. Then come the requests."},
                              {"n": 2, "kind": "text", "text": "Yes: **bold**, `code`, and\n\n| word | number |\n|---|---|\n| één | 1 |\n| €uro | 2 |", "done": True}]
    alive()
    m.term("open")
    try:
        note("ok   the terminal is open")
        until = time.monotonic() + 4
        while time.monotonic() < until:
            m.frame()
            time.sleep(0.02)
        size, many = m.term("size"), len(KEYS) + 5
        note(f"ok   the screen is drawn, {size}")
        for i, (name, *fine) in enumerate(KEYS, 1):
            ask(m, f"{i} of {many}", f"Press {name}", lambda events: set(fine) & set(events))
        if WINDOWS:  # only there: nobody's clipboard is changed by a test
            m.clipboard("one\ntwo")
        ask(m, f"{many - 4} of {many}", "Press Ctrl + V to paste", lambda events: ("paste", "one\ntwo") in events)
        ask(m, f"{many - 3} of {many}", "Click on this X", lambda events: any(e[0] == "down" and e[1:3] == (16, 3) for e in events))
        ask(m, f"{many - 2} of {many}", "Turn the mouse wheel", lambda events: any(e[0] == "wheel" for e in events))
        ask(m, f"{many - 1} of {many}", "Make the window a little larger or smaller", lambda events: m.term("size") != size)
        note(f"size before {size}, after {m.term('size')}")
        ask(m, f"{many} of {many}", "Did the first screen look good, with colors and a table? Press y or n", lambda events: ("text", "y") in events or ("text", "n") in events)
    finally:
        m.term("close")


def programs(m):
    """Harmless programs, by the same way as the agent's own."""
    for code in ("r = sh(\"echo 'één €'\")\nprint(ascii(r), r.code)", "print(sh('exit 3').code)", "print(sh('Get-Item nothing-here'))",
                 "r = sh('git clone -q nothing-here x 2>&1')\nprint(r.code, r)", "r = sh('cmd /c \"echo progress 1>&2\" 2>&1')\nprint(r.code, r)",
                 "import subprocess, sys\nprint(subprocess.run([sys.executable, '-c', 'print(1)'], capture_output=True).stdout)"):
        alive()
        begun = time.monotonic()
        out = m.attempt(m.s["agent"], "python", {"code": code, "note": "try"})
        note(f"ran in {time.monotonic() - begun:.1f}s: {out!r}")
    left = m.programs()
    note(f"{'NOT ' if left else 'ok  '} still running: {left}")


def guard(m):
    """The commands are only judged. Nothing of this list ever runs."""
    asked, space = [], m.s["live"]["guard"]
    real, space["need"] = space["need"], lambda kind, text, folder=None: asked.append(kind)
    try:
        for command, wanted in [(one, True) for one in ASKS] + [(one, False) for one in QUIET]:
            asked.clear()
            m.piece("guard").guard(command)
            note(f"{'ok  ' if bool(asked) == wanted else 'NOT '} {command}: {asked or 'nothing asked'}")
    finally:
        space["need"] = real


def crash(m):
    """A program that breaks down while it has the screen: the console must be as before."""
    alive()
    own = m.piece("parent")
    own.kernel().SetErrorMode(3)  # no window that says that Python has stopped working, here and in what is started
    before = [own.mode(one) for one in own.handles()]
    code = subprocess.run([sys.executable, "-X", "utf8", __file__, "--parent"], stdin=0).returncode & 0xFFFFFFFF
    after = [own.mode(one) for one in own.handles()]
    note(f"{'ok  ' if before == after and code == 0xC0000005 else 'NOT '} after a crash: code {code:#x}, console before {before}, after {after}")


PARTS = {"screen": screen, "programs": programs, "guard": guard, "crash": crash}


def one_part(name):
    """In a process of its own: a part that hangs or breaks down takes nothing else with it."""
    alive.file = open(os.path.join(TEMP, "stacks"), "w", encoding="utf-8")
    alive()
    try:
        m = boot(os.environ["MONOLITH_HOME"])
        m.new_agent()
        PARTS[name](m)
        m.stop_programs()
    except KeyboardInterrupt:
        note("NOT  the user ended this part")
    except Exception:
        note("NOT  " + traceback.format_exc())
    faulthandler.cancel_dump_traceback_later()


def keeper():
    """A function that puts the terminal back as it is now, whatever a part has left behind."""
    if WINDOWS:
        exec((ROOT / "monolith/windows/parent.py").read_text("utf-8"), own := {})
        fin, fout = own["handles"]()
        modes = own["mode"](fin), own["mode"](fout)
        return lambda: (own["put"](fout, own["OFF"]), own["kernel"]().FlushConsoleInputBuffer(fin), own["mode"](fin, modes[0]), own["mode"](fout, modes[1]))
    import termios
    exec((ROOT / "monolith/pieces/term.py").read_text("utf-8"), own := {})
    modes = termios.tcgetattr(0)
    return lambda: (os.write(1, own["CUT"] + own["OFF"]), termios.tcsetattr(0, termios.TCSAFLUSH, modes))


def supervised(name):
    """Start a part, wait for it, and see to what it leaves."""
    print({"screen": "", "programs": "Some programs ...", "guard": "The guard ...", "crash": "A crash on purpose, unseen ..."}[name], flush=True)
    note(f"\n-- {name} --")
    back, stacks = keeper() if name == "screen" else None, Path(TEMP, "stacks")
    with open(os.path.join(TEMP, "out-" + name), "w+b") as out:
        process = start(["--part", name], out, name == "screen")
        while process.poll() is None:
            try:
                time.sleep(0.1)
            except KeyboardInterrupt:  # it gets it too, or has it as a key
                if name != "screen":
                    end(process)
        out.seek(0)
        said = out.read().decode("utf-8", "replace").strip()
    if back:
        back()
    if process.returncode:
        note(f"NOT  {name} ended with code {process.returncode}; where it stood, if it hung:\n{stacks.read_text('utf-8', 'replace') if stacks.exists() else ''}\n{said[-3000:]}")


def red(text):
    """(test files with only their red tests, other parts) from a report. A file that was cut off comes back as a whole."""
    files, parts, part = [], [], ""
    for row in text.splitlines():
        if found := re.match(r"-- (\w+) --", row):
            part = found[1]
        elif found := re.match(r"NOT  tests (\w+)(.*?): (.*) (\d+) failed", row):
            files.append([found[1], found[2], set() if int(found[4]) and "were good, then" not in found[3] and int(found[4]) <= 40 and found[1] != "windows" else None])
        elif files and files[-1][2] is not None and (found := re.match(r"     \S+: (test_\w+) \(", row)):
            files[-1][2].add(found[1])
        elif row.startswith(("NOT", "still running: [\"", "still running: ['")) and part and part not in parts and not re.search(r"alt\+enter|ctrl\+w", row):  # these are fine
            parts.append(part)
    return [name + (f" ={','.join(sorted(names))}" if names else share) for name, share, names in files], parts


def main():
    if WINDOWS and not sys.flags.utf8_mode:  # as mono starts itself
        sys.exit(subprocess.run([sys.executable, "-X", "utf8", *sys.argv]).returncode)
    if "--tests" in sys.argv:
        sys.exit(tests(sys.argv[-1]))
    if "--part" in sys.argv:
        sys.exit(one_part(sys.argv[-1]))
    if "--parent" in sys.argv:
        exec((ROOT / "monolith/windows/parent.py").read_text("utf-8"), space := {})
        space["parent"]()  # comes back in the child, which then crashes
        boot(os.environ["MONOLITH_HOME"]).term("open")
        faulthandler._read_null()  # ctypes turns such a crash into an ordinary error
    if WINDOWS and sys.stdout.isatty():
        exec((ROOT / "monolith/windows/parent.py").read_text("utf-8"), own := {})
        own["mode"](own["handles"]()[1], own["mode"](own["handles"]()[1]) | 5)  # the console obeys sequences, for the page before the screen
    only, os.environ["MONOLITH_TRY"] = "--screen" in sys.argv, TEMP
    files, parts = (red(REPORT.read_text("utf-8")) if REPORT.exists() else ([], [])) if "--failed" in sys.argv else ([] if only else FILES, ["screen"] if only else [*PARTS])
    if CI:  # on GitHub, where nobody sits in front of it
        os.environ["MONOLITH_CI"], parts = "1", ["programs", *("guard", "crash") * WINDOWS]
    if not files and not parts:
        sys.exit("Nothing is red in the monolith-windows.txt of this folder, or it is not here.")
    REPORT.write_text("", "utf-8")
    note(f"{platform.system()} {platform.version()}, Python {platform.python_version()} {platform.machine()}, Windows Terminal {'WT_SESSION' in os.environ}")
    if files:
        print("First the tests: some minutes without you, the row below shows that it goes on. Ctrl+C skips them. Then it is your turn.\n", flush=True)
        there = tops()
        all_tests(files)
        if left := tops() - there:
            note(f"NOT  since the tests began there is something new on the disk: {sorted(os.path.basename(one) for one in left)}")
    try:
        "screen" in parts and input("\x1b[2J\x1b[HYour turn, about 2 minutes. You see Monolith's screen for 4 seconds, then 14 small requests one after the other.\n"
              "Ctrl+C ends this part. Press Enter to begin. ")
        "screen" in parts and supervised("screen")
    except (KeyboardInterrupt, EOFError):
        note("NOT  the user left out the screen")
    for name in ("programs", *("guard", "crash") * WINDOWS):
        name in parts and supervised(name)
    bad = sum(line.startswith("NOT ") for line in REPORT.read_text("utf-8").splitlines())
    if CI:
        report = REPORT.read_text("utf-8")
        rows = [row[:300] for row in report.splitlines() if re.match(r"NOT |     (FAIL|ERROR): ", row)]
        said = "\n".join([report.splitlines()[0], f"{len(rows)} rows of failures" if rows else "Everything is green.", *rows])
        print(report, "\n" + "=" * 80 + "\n" + said)
        if "GITHUB_STEP_SUMMARY" in os.environ:  # the page of the run shows it without opening a log
            with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as file:
                file.write(f"```text\n{said}\n```\n")
        sys.exit(bool(rows))
    print(f"\nDone. {f'{bad} checks failed' if bad else 'All checks passed'}. Please send back this file:\n{REPORT}")
    import shutil
    shutil.rmtree(TEMP, ignore_errors=True)


if __name__ == "__main__":
    main()
