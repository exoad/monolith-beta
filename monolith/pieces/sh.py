"""Runs shell commands."""
import codecs, re, subprocess, threading, time

TOOL = True


class Output(str):
    """The text a command printed, errors included; .code is its exit code, .ok says whether it worked."""
    code, ok, stderr = 0, True, ""
    returncode = property(lambda self: self.code)
    output = stdout = property(str)


def sh(command, timeout=120, cwd=None):
    """Run a shell command; returns its output as text, with .code and .ok; it ends after timeout seconds."""
    local = m.s["local"]
    agent, call = getattr(local, "agent", None), getattr(local, "call", None)
    own = m.piece("programs")
    process = subprocess.Popen(own.shell(command), **{**own.APART, "cwd": cwd, "stdin": subprocess.DEVNULL, "stdout": subprocess.PIPE,
                                                      "stderr": subprocess.STDOUT})
    own.follow(process, command)
    lines, begun, shown, then = [], time.monotonic(), 0, 0.0

    def collect():
        decode = codecs.getincrementaldecoder("utf-8")("replace").decode
        while data := process.stdout.read1(65536):  # as it comes: a progress bar has no line ends
            lines.append(decode(data))
        lines.append(decode(b"", True))

    reader = threading.Thread(target=collect, daemon=True)
    reader.start()
    if agent:
        agent["procs"].append(process)
    try:
        while process.poll() is None:
            reader.join(0.05) if reader.is_alive() else time.sleep(0.02)
            if len(lines) != shown and agent and time.monotonic() - then >= 0.1:
                shown, then = len(lines), time.monotonic()
                local.item["tail"] = m.tail(lines)  # for the screen, while it runs
                local.item["latest"] = (local.item["tail"] or [""])[-1][:120]
                if call:
                    call["latest"] = local.item["latest"]
                m.touch()
            if timeout and time.monotonic() - begun > timeout:
                raise TimeoutError(f"stopped after {timeout} seconds, pass timeout= for longer\n{''.join(lines)[-2000:]}")
        reader.join(0.3)
        if not reader.is_alive():
            process.stdout.close()
    finally:
        if process.returncode is None:
            own.end(process.pid, True, True)
            process.wait()
        if agent and process in agent["procs"]:
            agent["procs"].remove(process)
        for one in filter(None, (agent and local.item, call)):
            one["latest"] = ""
    text = "".join(lines)
    out, quiet = Output(re.sub(r"\r(?=\n)|\x1b\[[\d;]*m", "", text) if m.s["windows"] else text), m.piece("circle").harmless(command)
    out.code = 0 if process.returncode in (141, -13) else process.returncode
    out.ok = out.code == 0 or quiet and out.code == 1 and not out.strip()
    if out.ok and not quiet and m.piece("outcome").bad_line(out):
        out.ok = False
    return out
