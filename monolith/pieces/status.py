"""The always-visible line, set into the lower edge of the text box: model and folder left, context or time right."""
import os
import time


def status(width):
    """The always-visible line: returns (left, right), two short texts. Add to left to always show something. Runs every frame: keep it quick."""
    agent, home = m.s["agent"], os.path.expanduser("~")
    folder = str(agent.get("cwd") or "")
    if (folder + os.sep).startswith(home + os.sep):
        folder = "~" + folder[len(home):]
    if len(folder) > max(16, width // 2):
        folder = "…/" + os.path.basename(folder)
    left = (agent.get("model") or "no model yet") + " · " + folder
    marked = m.s["ui"].get("marked") if m.s["ui"].get("near") else None  # what can be done with the chosen row
    does = marked and ("<CR> to close" if marked[1:] and marked[1] in m.s["ui"]["open"] else {"enter": "<CR> to go in", "up": "<CR> to go back", "copy": "<CR> to copy"}.get(marked[0], "<CR> to open"))
    since = agent["started"] if agent.get("busy") else m.s.get("user") and m.piece("user")._working()
    if since is not None:
        seconds = max(0, int(time.monotonic() - since))
        spent = "%ds" % seconds if seconds < 60 else "%dm %02ds" % divmod(seconds, 60)
        return left, spent + " · " + (does or ("<Esc> to go back" if m.s["ui"].get("path") else "<Esc> to stop"))
    if does:
        return left, does
    percent = int(agent.get("percent") or 0)
    return left, "%d%%" % percent if percent >= 5 else "/quit to leave" if not agent.get("items") and width >= len(left) + 30 else ""
