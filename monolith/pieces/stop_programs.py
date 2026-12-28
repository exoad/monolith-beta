"""Ends the programs that the agent left running."""
import time


def stop_programs():
    """End them, first politely; returns their names."""
    own = m.piece("programs")
    rows = own.table()
    left = [pid for pid, _ in rows]
    for hard in (False, True):
        for pid in left:
            own.end(pid, hard)
        until = time.monotonic() + 0.5
        while left and time.monotonic() < until:
            left = [pid for pid in left if own.alive(pid)]
            time.sleep(0.01 if left else 0)
    if rows:
        m.touch()
    return own.short(rows)
