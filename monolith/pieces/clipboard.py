"""Puts text on the clipboard: with the system's own program, and through the terminal, which also works over ssh."""
import base64
import subprocess


def clipboard(text):
    for program in ("pbcopy", "wl-copy", "xclip -selection clipboard", "clip.exe"):  # the last on Windows, and in WSL
        try:
            done = subprocess.run(program.split(), input=text.encode("utf-16" if program == "clip.exe" else "utf-8"), timeout=2, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if not done.returncode:  # wl-copy may be there and the screen another one
                break
        except (OSError, subprocess.SubprocessError):
            continue
    if len(text) < 70000:
        m.term("write", "\x1b]52;c;" + base64.b64encode(text.encode()).decode() + "\x1b\\")
