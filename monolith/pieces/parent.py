"""The small process that the shell waits for: however the program ends, the terminal is then as before."""
import _signal as signal
import os, sys, time

QUIET = {"run", "pieces", "undo", "remove", "restore", "--selfcheck", "--help", "-h"}  # these need no screen
MODES = ("1049", "1000", "1002", "1003", "1006", "1004", "2004")  # own screen, mouse, focus, bracketed paste
OFF = ("\x1b[?2026l\x1b[<u\x1b[>4;0m\x1b[0 q\x1b]112\x1b\\\x1b[0m\x1b[?7h" + "".join("\x1b[?%sl" % mode for mode in reversed(MODES)) + "\x1b[?25h").encode()
CUT = b"\x18\x1b\\"  # ends a sequence that was sent in part
CRASHES = {**dict.fromkeys((signal.SIGSEGV, signal.SIGBUS, signal.SIGABRT, signal.SIGILL, signal.SIGFPE, signal.SIGTRAP), "a crash in the code it ran"),
           signal.SIGKILL: "the system, for lack of memory, or by kill -9"}


def parent():
    """Run the program as a child, and wait. The shell takes the terminal back only after that. The child knows from
    MONOLITH_NOTE that it is one: the ends of two pipes, one to leave word which chat is saved, one that closes with the parent.
    Returns what the program is to know of all this."""
    screen = not QUIET & set(sys.argv[1:])
    if "MONOLITH_NOTE" in os.environ:
        note, life = map(int, os.environ.pop("MONOLITH_NOTE").split())
        os.set_inheritable(note, False), os.set_inheritable(life, False)
        return {"screen": screen, "note": note, "parent": life}
    if not screen or os.name != "posix":
        return {"screen": screen}
    import termios
    try:
        cooked = termios.tcgetattr(0)
    except termios.error:
        return {"screen": screen}  # no terminal, nothing to give back
    (said, note), (life, _) = os.pipe(), os.pipe()
    os.set_inheritable(note, True), os.set_inheritable(life, True)
    child = os.posix_spawn(sys.executable, [sys.executable, *sys.orig_argv[1:]], {**os.environ, "MONOLITH_NOTE": f"{note} {life}"})

    def forward(number, _):  # one that comes twice does no harm
        try:
            os.kill(child, number)
        except ProcessLookupError:
            pass  # it has just ended
    for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(number, forward)
    code = os.waitstatus_to_exitcode(os.waitpid(child, 0)[1])
    os.set_blocking(said, False)
    try:
        chats = os.read(said, 65536).decode("utf-8", "replace").split("\n")  # the last one counts
        saved = "".join(c for c in chats[-2] if c.isprintable()).strip()
    except BlockingIOError:
        saved = ""
    try:
        left = cooked[3] & termios.ICANON and not termios.tcgetattr(0)[3] & termios.ICANON
        if left:
            os.write(1, CUT + OFF)
            time.sleep(0.2)  # what the mouse has sent until now is not for the shell
            termios.tcsetattr(0, termios.TCSAFLUSH, cooked)
        if left or -code in CRASHES:
            why = CRASHES.get(-code, "the code it ran")
            os.write(1, f"Monolith was ended by {why}.{f' The chat is saved: mono --resume {saved}' * bool(saved)}\n".encode())
    except (OSError, termios.error):
        pass  # the terminal is gone
    os._exit(code if code >= 0 else 128 - code)
