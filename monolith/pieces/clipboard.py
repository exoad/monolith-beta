"""Puts text on the clipboard: with the system's own program, and through the terminal, which also works over ssh."""
import base64
import subprocess


def clipboard(text):
    for program in ("pbcopy", "wl-copy", "xclip -selection clipboard"):
        try:
            subprocess.run(program.split(), input=text.encode(), timeout=2, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            break
        except (OSError, subprocess.SubprocessError):
            continue
    if len(text) < 70000:
        m.term("write", "\x1b]52;c;" + base64.b64encode(text.encode()).decode() + "\x1b\\")
