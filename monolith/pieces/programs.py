"""Finds programs that the agent started and that still run."""
import os, subprocess


def started():
    """False only when it is certain that nothing the agent started is left; it costs nothing to ask."""
    if m.s.get("groups"):
        return True
    try:
        os.waitid(os.P_ALL, 0, os.WEXITED | os.WNOHANG | os.WNOWAIT)
        return True
    except ChildProcessError:
        return False
    except (AttributeError, OSError):  # this system cannot tell
        return True


def table():
    """(pid, command) of every program that is a child of this one or was started by sh, and that still runs."""
    groups = m.s.setdefault("groups", {})
    for group in list(groups):
        try:
            os.killpg(group, 0)
        except PermissionError:
            pass
        except OSError:
            del groups[group]
    if not started():
        return []
    try:
        text = subprocess.run(["/bin/ps", "-axo", "pid=,ppid=,pgid=,stat=,command="], capture_output=True, text=True, timeout=5, start_new_session=True).stdout  # ctrl+c must not cut it off
    except (OSError, subprocess.SubprocessError):
        text = ""
    if not text:
        return list(groups.items())
    rows = [(line.split(None, 4) + [""])[:5] for line in text.splitlines()]
    return [(int(pid), command) for pid, parent, group, state, command in rows if "Z" not in state
            and (int(parent) == os.getpid() or int(group) in groups) and "/bin/ps" not in command]


def short(rows):
    return [" ".join([c.split()[0].rsplit("/", 1)[-1], *c.split()[1:]])[:80] for _, c in rows if c.strip()]


def users(pid):
    """True for a program that the user's own Python has started."""
    try:
        return os.getpgid(pid) in (m.s.get("user") or {}).get("groups", ())
    except OSError:
        return False


def programs():
    """Short names of what the agent started and that still runs."""
    return short([row for row in table() if not users(row[0])])
