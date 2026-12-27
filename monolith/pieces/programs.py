"""Finds programs that the agent started and that still run, and how much memory they take."""
import ctypes, os, subprocess, sys, time

UNIT = 1 if sys.platform == "darwin" else 1024  # what the system counts ru_maxrss in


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
    """(pid, command) of every program that is a child of this one or was started by sh."""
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
        text = subprocess.run(["/bin/ps", "-axo", "pid=,ppid=,pgid=,stat=,command="], capture_output=True, text=True,
                              timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        text = ""
    if not text:
        return list(groups.items())
    rows = [(line.split(None, 4) + [""])[:5] for line in text.splitlines()]
    return [(int(pid), command) for pid, parent, group, state, command in rows if "Z" not in state
            and (int(parent) == os.getpid() or int(group) in groups) and "/bin/ps" not in command]


def largest():
    """The bytes that the largest program of the running work has in memory now, or None."""
    groups, left = m.s.get("groups", {}), m.s.get("left", ())
    if not started():
        return None
    try:
        text = subprocess.run(["/bin/ps", "-axo", "pid=,ppid=,pgid=,rss=,ucomm="], capture_output=True, text=True,
                              timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    rows = [line.split(None, 4) for line in text.splitlines()]
    sizes = [int(size) for pid, parent, group, size, name in rows if int(pid) not in left and name.strip() != "ps"
             and (int(parent) == os.getpid() or int(group) in groups)]
    return max(sizes) * 1024 if sizes else None


def resident():
    """The bytes that this program itself has in memory now, or None if the system does not say."""
    try:
        if sys.platform == "darwin":
            facts = (ctypes.c_uint64 * 32)()
            if ctypes.CDLL(None).proc_pid_rusage(os.getpid(), 0, facts):
                return None
            return facts[2 + 6]  # after the 16 bytes of the id: times, wakeups, pageins, wired, then resident
        with open("/proc/self/statm") as file:
            return int(file.read().split()[1]) * os.sysconf("SC_PAGE_SIZE")
    except (OSError, AttributeError, ValueError):
        return None


def busy(thread):
    """The seconds that a thread has kept the processor busy, or None if the system does not say."""
    try:
        if hasattr(time, "pthread_getcpuclockid"):
            return time.clock_gettime(time.pthread_getcpuclockid(thread.ident))
        if sys.platform != "darwin":
            return None
        lib, facts, size = ctypes.CDLL(None), (ctypes.c_int32 * 10)(), ctypes.c_uint32(10)
        port = lib.pthread_mach_thread_np(ctypes.c_void_p(thread.ident))
        return None if lib.thread_info(port, 3, facts, ctypes.byref(size)) else facts[0] + facts[1] / 1e6
    except (OSError, AttributeError):  # it has just ended
        return None


def short(rows):
    return [" ".join([c.split()[0].rsplit("/", 1)[-1], *c.split()[1:]])[:80] for _, c in rows if c.strip()]


def programs():
    """Short names of what still runs."""
    return short(table())
