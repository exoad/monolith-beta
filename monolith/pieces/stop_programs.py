"""Ends the programs that the agent left running."""
import os, signal, time


def alive(pid):
    """True while it runs; a program that ended but was not collected yet does not count."""
    try:
        os.kill(pid, 0)
        return os.waitid(os.P_PID, pid, os.WEXITED | os.WNOHANG | os.WNOWAIT) is None
    except ProcessLookupError:
        return False
    except (AttributeError, OSError):  # not a child of this program, but it runs
        return True


def stop_programs():
    """End them, first politely; returns their names."""
    rows = m.piece("programs").table()
    left = [pid for pid, _ in rows]
    for sign in (signal.SIGTERM, signal.SIGKILL):
        for pid in left:
            try:
                os.kill(pid, sign)
            except OSError:
                pass
        until = time.monotonic() + 0.5
        while left and time.monotonic() < until:
            left = [pid for pid in left if alive(pid)]
            time.sleep(0.01 if left else 0)
    if rows:
        m.touch()
    return m.piece("programs").short(rows)
