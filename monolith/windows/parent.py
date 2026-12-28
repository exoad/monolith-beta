"""The small process that the shell waits for, on Windows: however the program ends, the console is then as before."""
import _signal as signal
import ctypes, os, sys, time

QUIET = {"run", "pieces", "undo", "remove", "restore", "--selfcheck", "--help", "-h"}  # these need no screen
MODES = ("1049", "1000", "1002", "1003", "1006", "1004", "2004", "9001")  # as elsewhere; the last: each key with ctrl, alt and shift
OFF = "\x18\x1b\\\x1b[?2026l\x1b[0 q\x1b]112\x1b\\\x1b[0m\x1b[?7h" + "".join("\x1b[?%sl" % mode for mode in reversed(MODES)) + "\x1b[?25h"


def kernel(known=[]):
    if not known:
        known.append(ctypes.WinDLL("kernel32"))
        for name in ("CreateFileW", "OpenProcess", "CreateEventW", "CreateJobObjectW"):
            getattr(known[0], name).restype = ctypes.c_void_p
    return known[0]


def handles():
    """The console itself, wherever input and output of the program go. OSError if there is none."""
    out = [kernel().CreateFileW(name, 0xC0000000, 3, None, 3, 0, None) for name in ("CONIN$", "CONOUT$")]
    if {None, ctypes.c_void_p(-1).value} & set(out):
        raise OSError("there is no console")
    return [ctypes.c_void_p(one) for one in out]


def shows(fd):
    """True if what is written there comes on a console; not for a file, a pipe or NUL."""
    import msvcrt
    return bool(kernel().GetConsoleMode(ctypes.c_void_p(msvcrt.get_osfhandle(fd)), ctypes.byref(ctypes.c_uint32())))


def mode(handle, new=None):
    """The mode of the console, after setting a new one."""
    now = ctypes.c_uint32()
    if new is not None and not kernel().SetConsoleMode(handle, new) or not kernel().GetConsoleMode(handle, ctypes.byref(now)):
        raise OSError("the console refused")
    return now.value


def put(handle, text):
    done = ctypes.c_uint32()
    for at in range(0, len(text), 8000):  # it takes no more than 64 KB at once
        data = text[at:at + 8000].encode("utf-16-le", "replace")
        kernel().WriteConsoleW(handle, data, len(data) // 2, ctypes.byref(done), None)


def parent():
    """Run the program as a child, which reads and writes all files as UTF-8, and wait. The child knows from MONOLITH_NOTE
    that it is one: a file to leave word which chat is saved."""
    lib, screen = kernel(), not QUIET & set(sys.argv[1:])
    if "MONOLITH_NOTE" in os.environ:
        os.environ["MONOLITH_NOTE"] = str(os.open(os.environ["MONOLITH_NOTE"], os.O_WRONLY | os.O_APPEND))  # the loader takes it
        return
    page = lib.GetConsoleOutputCP()
    lib.SetConsoleOutputCP(65001)
    if sys.flags.utf8_mode and not screen:
        import atexit
        atexit.register(lib.SetConsoleOutputCP, page)
        return
    import subprocess, tempfile
    before = None
    try:
        fin, fout = handles()
        before = mode(fin), mode(fout)
    except OSError:
        pass  # nothing to give back
    note, path = tempfile.mkstemp(prefix="mono-")
    os.close(note)
    for number in (signal.SIGINT, signal.SIGBREAK):
        signal.signal(number, signal.SIG_IGN)  # the child gets it too, and decides
    child = subprocess.Popen([sys.executable, *sys.orig_argv[1:]], stdin=0, stdout=1, stderr=2,
                             env={**os.environ, "MONOLITH_NOTE": path, "PYTHONUTF8": "1"})
    code = child.wait()
    with open(path, encoding="utf-8", errors="replace") as file:
        saved = "".join(c for c in (["", *file.read().split()])[-1] if c.isprintable())
    os.unlink(path)
    if before:
        try:
            left, crash = mode(fin) != before[0], code >= 0xC0000000 and code != 0xC000013A  # that one is ctrl+c
            if left:
                put(fout, OFF)
                time.sleep(0.2)  # what the mouse has sent until now is not for the shell
                lib.FlushConsoleInputBuffer(fin)
            mode(fin, before[0]), mode(fout, before[1])
            if left or crash:
                why = "a crash in the code it ran" if crash else "the code it ran"
                put(fout, f"Monolith was ended by {why}.{f' The chat is saved: mono --resume {saved}' * bool(saved)}\r\n")
        except OSError:
            pass  # the console is gone
    lib.SetConsoleOutputCP(page)
    os._exit(code if code < 2 ** 31 else code - 2 ** 32)
