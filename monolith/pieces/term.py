"""The terminal: open, close, size, read, write, on the private copies of its descriptors."""
import fcntl
import os
import select
import signal
import struct
import subprocess
import sys
import tempfile
import termios
import time
import tty

MODES = ("1049", "1000", "1002", "1003", "1006", "1004", "2004")  # own screen, mouse, focus, bracketed paste
OFF = ("\x1b[?2026l\x1b[<u\x1b[>4;0m\x1b[0 q\x1b]112\x1b\\\x1b[0m\x1b[?7h" + "".join("\x1b[?%sl" % mode for mode in reversed(MODES)) + "\x1b[?25h").encode()
CUT = b"\x18\x1b\\"  # ends a sequence that was sent in part
CRASHES = {**dict.fromkeys((signal.SIGSEGV, signal.SIGBUS, signal.SIGABRT, signal.SIGILL, signal.SIGFPE, signal.SIGTRAP), "a crash in the code it ran"),
           signal.SIGKILL: "the system, for lack of memory, or by kill -9"}


def term(do, arg=None):
    """term("open"), "close" (safe at any time), "size" -> (columns, rows), "read" (seconds to wait) -> bytes, "write",
    "late" -> True while the terminal has not taken all that was written."""
    ui = m.s["ui"]
    fin, fout = m.s.get("tty_in"), m.s.get("tty_out")
    fin, fout = 0 if fin is None else fin, 1 if fout is None else fout
    if do in ("write", "late"):
        return push(ui, fout, (arg or "").encode("utf-8", "replace"))
    elif do == "read":
        return pull(fin, arg)
    elif do == "size":
        try:
            rows, columns = struct.unpack("4H", fcntl.ioctl(fout, termios.TIOCGWINSZ, bytes(8)))[:2]
        except OSError:
            rows = columns = 0
        return columns or 80, rows or 24
    elif do == "open":
        ui["cooked"] = ui.get("cooked") or termios.tcgetattr(fin)
        tty.setraw(fin, termios.TCSADRAIN)  # keeps what was typed before the first picture
        try:  # an opening of its own, that never waits; the shell's own stays as it is
            ui["line"] = os.open(os.ttyname(fout), os.O_WRONLY | os.O_NONBLOCK | os.O_NOCTTY)
        except OSError:
            ui["line"] = None
        on = "".join("\x1b[?%sh" % mode for mode in MODES)
        if m.piece("draw").colors() == 8:  # does it keep a 24 bit color? keys reads the answer, whenever it comes
            on += "\x1b[48;2;1;2;3m\x1bP$qm\x1b\\\x1b[0m"
        push(ui, fout, (on + "\x1b[?25l\x1b[?7l\x1b[>1u\x1b[>4;2m\x1b[6 q\x1b[2J").encode())
        ui["sent"] = []
    elif do == "close" and ui.get("cooked"):
        cooked, ui["cooked"] = ui["cooked"], None
        ui["late"] = CUT if ui.get("late") else b""  # nobody waits for an old picture
        if not push(ui, fout, OFF, 30):  # else the parent does it
            restore(fin, fout, cooked)
        ui["late"], line, ui["line"] = b"", ui.get("line"), None
        if line is not None:
            os.close(line)


def restore(fin, fout, cooked):
    """The settings from before, when the terminal has all of the output, or after a second."""
    try:
        until = time.monotonic() + 1
        while struct.unpack("i", fcntl.ioctl(fout, termios.TIOCOUTQ, bytes(4)))[0] and time.monotonic() < until:
            time.sleep(0.002)
        termios.tcsetattr(fin, termios.TCSANOW, cooked)
        termios.tcflush(fin, termios.TCIFLUSH)
    except (OSError, termios.error):
        pass  # the terminal is gone


def note(text):
    """Leave word with the parent which chat is saved."""
    if m.s.get("note") is not None:
        os.pwrite(m.s["note"], text.encode().ljust(255), 0)


def parent():
    """Run the program as a child, and wait. However it ends, the terminal is then as before, and the shell, which waits
    for this process, takes it back only after that. The child knows from MONOLITH_NOTE that it is one."""
    try:
        cooked = termios.tcgetattr(0)
    except termios.error:
        return  # no terminal, nothing to give back
    with tempfile.TemporaryFile() as chat:
        child = subprocess.Popen([sys.executable, *sys.orig_argv[1:]], pass_fds=[chat.fileno()],
                                 env={**os.environ, "MONOLITH_NOTE": str(chat.fileno())})
        for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):  # one that comes twice does no harm
            signal.signal(number, lambda number, _: child.send_signal(number))
        code = child.wait()
        saved = "".join(c for c in os.pread(chat.fileno(), 255, 0).decode("utf-8", "replace") if c.isprintable()).strip()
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


def pull(fd, wait):
    data = b""
    if os.getppid() != m.s.get("parent", os.getppid()):
        m.s["quit"] = True  # the parent was killed, and the shell has the terminal
    try:
        while select.select([fd], [], [], 0 if data else wait or 0)[0]:
            more = os.read(fd, 65536)
            if not more:
                raise OSError("the terminal is gone")
            data += more
    except InterruptedError:
        pass
    except OSError:
        m.s["quit"] = True
    return data


def push(ui, fd, data, wait=0.05):
    """Send what the terminal takes at once. The rest is kept whole and goes first the next time: a sequence that stops in its
    middle would stand on the screen as text. True while something is left."""
    fd, until = fd if ui.get("line") is None else ui["line"], time.monotonic() + wait
    with m.s["lock"]:
        ui["late"] = ui.get("late", b"") + data
        while ui["late"]:
            try:
                ui["late"] = ui["late"][os.write(fd, ui["late"][:4096]):]
            except BlockingIOError:
                if time.monotonic() >= until:
                    break
                select.select([], [fd], [], 0.01)
            except TimeoutError:  # the clock of tui
                raise
            except OSError:  # the terminal is gone
                ui["late"] = b""
        return bool(ui["late"])
