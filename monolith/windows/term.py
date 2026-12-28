"""The terminal on Windows, through its console. Keys come out as the sequences that `keys` reads."""
import ctypes, os, re, struct, time

INPUT = 0x0200 | 0x0080 | 0x0008  # keys as sequences; no selecting with the mouse, which stops the output; news of the size
OUTPUT = 0x0001 | 0x0004 | 0x0008  # sequences are obeyed; the last column does not scroll
MOVES = {37: "1;%dD", 38: "1;%dA", 39: "1;%dC", 40: "1;%dB", 36: "1;%dH", 35: "1;%dF", 33: "5;%d~", 34: "6;%d~", 46: "3;%d~",
         13: "13;%du", 9: "9;%du", 27: "27;%du", 8: "127;%du"}  # by the number of the key


def term(do, arg=None):
    """term("open"), "close" (safe at any time), "size" -> (columns, rows), "wait" (seconds) for something to do, "read" -> bytes,
    "write", "late" -> True while the terminal has not taken all that was written, "news" ends a wait."""
    ui, own, lib = m.s["ui"], m.piece("parent"), m.piece("parent").kernel()
    if do == "news":
        return lib.SetEvent(m.s["news"])
    if do == "close" and not ui.get("cooked"):
        return
    if do in ("write", "size") and not own.shows(m.s["tty_out"]):  # as when a change is tried: that must not be seen
        return (80, 24) if do == "size" else os.write(m.s["tty_out"], arg.encode("utf-8", "replace"))
    ui["console"] = fin, fout = ui.get("console") or own.handles()
    if do == "write":
        with m.s["lock"]:
            own.put(fout, arg)
    elif do == "read":
        return pull(ui, fin, arg)
    elif do == "wait":
        wait(fin, arg)
    elif do == "size":
        info = ctypes.create_string_buffer(22)
        if not lib.GetConsoleScreenBufferInfo(fout, info):
            return 80, 24
        left, top, right, bottom = struct.unpack("<11h", info.raw)[5:9]
        return right - left + 1, bottom - top + 1
    elif do == "open":
        ui["cooked"] = ui.get("cooked") or (own.mode(fin), own.mode(fout))
        try:
            own.mode(fout, OUTPUT), own.mode(fin, INPUT)
        except OSError:
            raise m.piece("model").fail("This console is too old for the screen. Use Windows Terminal.") from None
        if m.s.get("note") is not None:
            m.s["parent"] = lib.OpenProcess(0x100000, 0, os.getppid())
        m.s["news"] = ctypes.c_void_p(lib.CreateEventW(None, 0, 0, None))
        ui.update(sent=[], deep=True, told=ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_uint32)(closing))  # kept, because Windows calls it
        lib.SetConsoleCtrlHandler(ui["told"], 1)
        own.put(fout, "".join("\x1b[?%sh" % one for one in own.MODES) + "\x1b[?25l\x1b[?7l\x1b[6 q\x1b[2J")
    elif do == "close":
        before, ui["cooked"] = ui["cooked"], None
        own.put(fout, own.OFF)
        try:
            lib.FlushConsoleInputBuffer(fin), own.mode(fin, before[0]), own.mode(fout, before[1])
        except OSError:
            pass  # the console is gone


def closing(kind):
    """The window is closed: Windows gives five seconds, enough to save the chat and the draft. Ctrl+c goes its usual way."""
    if kind >= 2:
        m.s["quit"] = True
        m.term("news")
        time.sleep(4.5)  # the program ends before that
    return kind >= 2


def note(text):
    """Leave word with the parent which chat is saved, once for each."""
    if m.s.get("note") is not None and m.s.get("noted") != text:
        m.s["noted"] = text
        os.write(m.s["note"], text.encode("utf-8", "replace") + b"\n")


def wait(fin, seconds):
    """As in the other term: until a key comes, which gives True, or news, or the end of the parent."""
    life, news = m.s.get("parent"), m.s.get("news") if seconds > 0.1 else None
    all_ = [one for one in (fin, news, life and ctypes.c_void_p(life)) if one]
    ready = m.piece("parent").kernel().WaitForMultipleObjects(len(all_), (ctypes.c_void_p * len(all_))(*all_), 0, int(min(seconds, 3600) * 1000))
    if ready == -1 or life and ready == len(all_) - 1:
        m.s["quit"] = True  # the console is gone, or the parent was killed and the shell has it
    return ready == 0


def pull(ui, fin, seconds=0):
    """What was typed. A key or a character that came in part waits for its rest, for one more read."""
    new, count = "", ctypes.c_uint32()
    while wait(fin, 0 if new else seconds or 0):
        records = ctypes.create_string_buffer(20 * 512)
        lib = m.piece("parent").kernel()
        if not lib.GetNumberOfConsoleInputEvents(fin, ctypes.byref(count)):
            m.s["quit"] = True
            break
        if not count.value:  # another program has taken it; reading would wait for the next key
            break
        if not lib.ReadConsoleInputW(fin, records, 512, ctypes.byref(count)):
            m.s["quit"] = True
            break
        for at in range(0, 20 * count.value, 20):
            kind, down, times, key, _, char, _ = struct.unpack("<HxxiHHHHI", records[at:at + 20])
            if kind == 4:
                ui["looks"] = None  # the window has another size
            elif kind == 1 and char and (down or key == 18):
                new += chr(char) * max(1, times)
        seconds = 0
    text, ui["half"] = ui.get("half", "") + new, ""
    if new and (half := re.search(r"(\x1b(\[[\d;]*)?|[\ud800-\udbff])$", text)):
        text, ui["half"] = text[:half.start()], half[0]
    return decoded(ui, text).encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace").encode()


def stroke(key=0, scan=0, char=0, down=0, state=0, count=1):
    """One key, as Windows describes it, as the text that `keys` knows."""
    shift, alt, ctrl = bool(state & 0x10), bool(state & 3), bool(state & 0xC)
    if not key or key == 18 and not down:  # not from a key; or alt and the number of a character
        return chr(char) * bool(char)
    if not down:
        return ""
    if char >= 32 and char != 127 and ctrl == alt and key not in MOVES:  # both at once is AltGr
        return chr(char) * count
    held = 1 + shift + 2 * alt + 4 * ctrl
    if key in MOVES:
        return (held == 1 and {13: "\r", 9: "\t", 8: "\x7f"}.get(key) or "\x1b[" + MOVES[key] % held) * count
    code = key + 32 if 65 <= key <= 90 else key if key == 32 or 48 <= key <= 57 else char
    return f"\x1b[{code};{held}u" if code >= 32 else chr(code) * bool(code)


def decoded(ui, text):
    """The input with each key that came as `ESC [ key ; scan ; char ; down ; state ; count _` as stroke gives it. In a
    paste every character is only itself."""
    out, start = "", "\x1b[27;1u[200~"  # the mark of a paste, when its esc came as a key
    for found in re.finditer(r"\x1b\[([\d;]*)_|.", text, re.S):
        one = found[0]
        if found[1] is not None:
            given = {name: int(n) for name, n in zip(("key", "scan", "char", "down", "state", "count"), found[1].split(";")) if n}
            one = stroke(**given) if not ui.get("pasting") else chr(given.get("char", 0)) * bool(given.get("down") and given.get("char"))
        out = (out + one).removesuffix(start) + "\x1b[200~" * (out + one).endswith(start)
        if out.endswith(("\x1b[200~", "\x1b[201~")):
            ui["pasting"] = out.endswith("0~")
    if "\x1b" not in out and not ui.get("pasting") and re.search(r"\r[^\r]", out):  # typed by nobody: a paste without its marks
        out = "\x1b[200~" + out + "\x1b[201~"
    return out
