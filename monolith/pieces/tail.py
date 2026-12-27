"""The last lines of an output that is still growing, as a terminal would show them."""
import re

KEEP, READ = 20, 8000
CODES = re.compile(r"(?:\x1b\[|\x9b)[0-9;:<=>?]*[ -/]*[@-~]|(?:\x1b[]PX^_]|[\x90\x98\x9d-\x9f])[^\x07\x1b\x9c\n]*(\x07|\x1b\\|\x9c)|\x1b[()][A-Z0-9]")


def clean(text):
    """A text that a terminal can only show: without its codes, and without any other control character."""
    return re.sub(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]", "", CODES.sub("", str(text)))


def tail(text, done=False):
    """At most KEEP lines from the end; a carriage return starts its line again, as progress bars do."""
    if not isinstance(text, str):  # pieces of text, the newest last
        some, size = [], 0
        for part in reversed(text):
            some.append(part[-READ:])
            size += len(part)
            if size > READ:
                break
        text = "".join(reversed(some))
    noisy = not done and len(text) > READ // 2 and "\r" not in text[text.rfind("\n") + 1:]
    text = CODES.sub("", text[-READ:])
    out = []
    for line in text.replace("\r\n", "\n").split("\n")[-3 * KEEP:-1 if noisy else None]:  # of a fast stream only whole lines
        line = next((x for x in reversed(line.split("\r")) if x.strip()), "").expandtabs(4).rstrip()
        if line:
            out.append(line)
    return out[-KEEP:]
