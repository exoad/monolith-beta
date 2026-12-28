"""Starts, finds and ends the programs of the agent."""
import os, signal, subprocess

APART = {"start_new_session": True}  # so that a program cannot read the keys or write on the screen
told = list  # what the model must know about this system: nothing


def shell(command):
    """The program with its arguments that runs a command."""
    import shutil
    bash = "/bin/bash" if os.path.exists("/bin/bash") else shutil.which("bash")  # Alpine has none, NixOS has it elsewhere
    return [bash, "-c", "set -o pipefail\n" + command] if bash else ["/bin/sh", "-c", command]


def follow(process, command):
    """Remember a program that was just started: stopping finds what it started by its group."""
    m.s.setdefault("groups", {})[process.pid] = command


def end(pid, hard=False, group=False):
    """End a program, or with group all that it started, politely or at once."""
    try:
        (os.killpg if group else os.kill)(pid, signal.SIGKILL if hard else signal.SIGTERM)
    except OSError:
        pass


def alive(pid):
    """True while it runs; a program that ended but was not collected yet does not count."""
    try:
        os.kill(pid, 0)
        return os.waitid(os.P_PID, pid, os.WEXITED | os.WNOHANG | os.WNOWAIT) is None
    except ProcessLookupError:
        return False
    except (AttributeError, OSError):  # not a child of this program, but it runs
        return True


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
        text = subprocess.run(["/bin/ps", "-axo", "pid=,ppid=,pgid=,stat=,command="], capture_output=True, text=True, timeout=5,
                              **APART).stdout  # else ctrl+c would end it too, halfway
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
