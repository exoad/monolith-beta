"""Starts, finds and ends programs on Windows. Each is a job: all that it starts belongs to it, and ends with it or with this program."""
import ctypes, os, re, shutil, struct, sys

APART = {"creationflags": 0x08000000, "stdin": 0, "stdout": 1, "stderr": 2}  # a console of its own that nobody sees; the output as elsewhere
BEFORE = ("$ProgressPreference = 'SilentlyContinue'; if ($PSStyle) { $PSStyle.OutputRendering = 'PlainText' }; "
          "[Console]::OutputEncoding = $OutputEncoding = [Text.UTF8Encoding]::new($false); "
          "$PSDefaultParameterValues['*:Encoding'] = 'utf8'; "  # else version 5 writes files that others cannot read
          "function _plain { begin { $global:bad = $false; $global:LASTEXITCODE = $null } process { if ($_ -isnot [Management.Automation.ErrorRecord]) { $_ } "
          "elseif ($_.FullyQualifiedErrorId -like 'NativeCommandError*') { [string]$_.TargetObject } else { $global:bad = $true; $_ } } }\n")
AFTER = ("\n$ok = $?; if ($joined) { if ($bad) { exit 1 } elseif ($null -ne $LASTEXITCODE) { exit $LASTEXITCODE } }; if ($ok) { exit 0 } elseif ($LASTEXITCODE) { exit $LASTEXITCODE } "
         "elseif ($LASTEXITCODE -eq 0 -and $Error -and $Error[0].FullyQualifiedErrorId -like 'NativeCommandError*') { exit 0 } else { exit 1 }")
PLAIN, STOP = " | _plain", "$PSDefaultParameterValues['*:ErrorAction'] = 'Stop'"
JOINS = re.compile(r"""@'\r?\n.*?\n'@|@"\r?\n.*?\n"@|'[^']*'|"(?:`.|[^"`])*"|\#[^\n]*|(?P<join>[2*]>&1)(?=\s*(?:[;)}\n]|\|(?!\|)|$))|(?P<stop>\$ErrorActionPreference\s*=\s*['"]?Stop\b['"]?)""", re.S | re.I)


def joined(command):
    """For version 5, which makes an error of every line that a program writes to stderr, as git and npm do with their progress,
    when 2>&1 joins it: those lines become text again, and 'Stop' counts for commands of PowerShell only."""
    last = max((found.end() for found in JOINS.finditer(command) if found["join"]), default=None)
    text = JOINS.sub(lambda found: found[0] + PLAIN if found["join"] else STOP if found["stop"] else found[0], command)
    return text, last is not None and not re.search(r"[;\n]\s*\S", command[last:])


def shell(command):
    """The program with its arguments that runs a command."""
    old = os.path.join(os.environ.get("SystemRoot", "C:\\Windows"), "System32\\WindowsPowerShell\\v1.0\\powershell.exe")
    new = shutil.which("pwsh")
    text, last = (command, False) if new else joined(command)
    return [new or old, "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", "$joined = $true; " * last + BEFORE + text + AFTER]


def told():
    """What the model must know about this system."""
    return [f"System: Windows; sh runs PowerShell {'7' if shutil.which('pwsh') else '5.1, without && and ||'}. Python: {sys.executable}"]


def follow(process, command):
    """Remember a program that was just started, as a job."""
    lib, groups = m.piece("parent").kernel(), m.s.setdefault("groups", {})
    if process.pid in groups:
        return
    job, limits = ctypes.c_void_p(lib.CreateJobObjectW(None, None)), bytearray(144)
    struct.pack_into("<I", limits, 16, 0x2000)  # it ends when nobody holds the job any more
    lib.SetInformationJobObject(job, 9, bytes(limits), 144)
    lib.AssignProcessToJobObject(job, ctypes.c_void_p(int(process._handle)))
    groups[process.pid], m.s.setdefault("jobs", {})[process.pid] = command, (job, process)


def end(pid, hard=False, group=False):
    """End a program and all that it started, at once: Windows knows no polite way."""
    if own := m.s.get("jobs", {}).get(pid):
        m.piece("parent").kernel().TerminateJobObject(own[0], 1)


def alive(pid):
    """True while it runs, or something that it started. The console that Windows puts behind each program ends a little later."""
    (job, process), lib, ids = m.s["jobs"][pid], m.piece("parent").kernel(), ctypes.create_string_buffer(8 + 8 * 500)
    if process.poll() is None:
        return True
    lib.QueryInformationJobObject(job, 3, ids, len(ids), None)
    for one in struct.unpack_from(f"<{struct.unpack_from('<I', ids, 4)[0]}Q", ids, 8):
        name, size, handle = ctypes.create_unicode_buffer(500), ctypes.c_uint32(500), ctypes.c_void_p(lib.OpenProcess(0x1000, 0, one))
        lib.QueryFullProcessImageNameW(handle, 0, name, ctypes.byref(size)), lib.CloseHandle(handle)
        if one != pid and name.value and not name.value.lower().endswith("conhost.exe"):
            return True
    return False


def table():
    """(pid, command) of every program that the agent started and that still runs, or something of it."""
    groups = m.s.setdefault("groups", {})
    for pid in [pid for pid in list(groups) if not alive(pid)]:
        m.piece("parent").kernel().CloseHandle(m.s["jobs"].pop(pid)[0]), groups.pop(pid)
    return list(groups.items())


def short(rows):
    return [" ".join(command.split())[:80] for _, command in rows]


def users(pid):
    """True for a program that the user's own Python has started."""
    return pid in (m.s.get("user") or {}).get("groups", ())


def programs():
    """Short names of what the agent started and that still runs."""
    return short([row for row in table() if not users(row[0])])
