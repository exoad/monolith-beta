"""The terminal: open, close, size, read, write, on the private copies of its descriptors."""
import fcntl
import os
import select
import struct
import sys
import termios
import time
import tty

MODES = ("1049", "1000", "1002", "1003", "1006", "1004", "2004")  # own screen, mouse, focus, bracketed paste
OFF = ("\x1b[?2026l\x1b[<u\x1b[>4;0m\x1b[0 q\x1b]112\x1b\\\x1b[0m\x1b[?7h" + "".join("\x1b[?%sl" % mode for mode in reversed(MODES)) + "\x1b[?25h").encode()
CUT = b"\x18\x1b\\"  # ends a sequence that was sent in part


def term(do, arg=None):
    """term("open"), "close" (safe at any time), "size" -> (columns, rows), "wait" (seconds) for something to do, "read" -> bytes,
    "write", "late" -> True while the terminal has not taken all that was written, "news" ends a wait."""
    if do == "news":
        try:
            return os.write(m.s["news"][1], b"!")
        except BlockingIOError:
            return  # it has not read the last ones yet
    ui = m.s["ui"]
    fin, fout = m.s["tty_in"], m.s["tty_out"]
    if do in ("write", "late"):
        return push(ui, fout, (arg or "").encode("utf-8", "replace"))
    elif do == "read":
        return pull(fin, arg)
    elif do == "wait":
        wait(fin, arg)
    elif do == "size":
        try:
            rows, columns = struct.unpack("4H", fcntl.ioctl(fout, termios.TIOCGWINSZ, bytes(8)))[:2]
        except OSError:
            rows = columns = 0
        return columns or 80, rows or 24
    elif do == "open":
        ui["cooked"] = ui.get("cooked") or termios.tcgetattr(fin)
        m.s["news"] = os.pipe()
        if m.s.get("note") is not None:
            m.s["parent"] = life(os.getppid())
        [os.set_blocking(end, False) for end in m.s["news"]]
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
        if not push(ui, fout, OFF, 30):  # else mono.sh does it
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
    """Leave word with mono.sh which chat is saved."""
    if m.s.get("note") is not None:
        os.pwrite(m.s["note"], "".join(c for c in text if c.isprintable()).encode("utf-8", "replace").ljust(255), 0)


def life(pid):
    """Something to wait for that is ready when this program has ended."""
    if sys.platform == "linux":
        try:
            return os.pidfd_open(pid)
        except (AttributeError, OSError):  # an older system, or a container that forbids it
            return None
    queue = select.kqueue()
    queue.control([select.kevent(pid, select.KQ_FILTER_PROC, select.KQ_EV_ADD, select.KQ_NOTE_EXIT)], 0)
    return queue


def wait(fd, seconds):
    """Sleep until a key comes, which gives True, or until touch() has news; at most so many seconds. A short wait is the
    pace of something that moves, and news do not make it faster."""
    news, life = m.s.get("news") if seconds > 0.1 else None, m.s.get("parent")
    ready = select.select([one for one in (fd, news and news[0], life) if one is not None], [], [], seconds)[0]
    if life in ready:
        m.s["quit"] = True  # the parent was killed, and the shell has the terminal
    if news and news[0] in ready:
        os.read(news[0], 65536)
    return fd in ready


def pull(fd, seconds=0):
    """What was typed."""
    data = b""
    try:
        while wait(fd, 0 if data else seconds or 0):
            more = os.read(fd, 65536)
            if not more:
                raise OSError("the terminal is gone")
            data += more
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
