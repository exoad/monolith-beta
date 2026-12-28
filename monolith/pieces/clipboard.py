"""Puts text on the clipboard: with the system's own program, and through the terminal, which also works over ssh."""
import base64
import os
import subprocess


def clipboard(text):
    """None when a program took it, else what to say: no terminal tells whether it took the text."""
    env, took = os.environ, False
    for program in ("pbcopy", "wl-copy", "xclip -selection clipboard", "clip.exe"):  # the last on Windows, and in WSL
        try:
            done = subprocess.run(program.split(), input=text.encode("utf-16" if program == "clip.exe" else "utf-8"), timeout=2, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if took := not done.returncode:  # wl-copy may be there and the screen another one
                break
        except (OSError, subprocess.SubprocessError):
            continue
    if short := len(text) < 70000:
        m.term("write", "\x1b]52;c;" + base64.b64encode(text.encode()).decode() + "\x1b\\")
    if took:
        return None
    helps = "" if env.get("SSH_CONNECTION") or env.get("SSH_TTY") else "wl-clipboard" if env.get("WAYLAND_DISPLAY") else "xclip" if env.get("DISPLAY") else ""
    said = "Sent to the terminal." + " Not on the clipboard?" * bool(helps) if short else "Not copied: too long for the terminal."
    return said + f" Install {helps}." * bool(helps)
