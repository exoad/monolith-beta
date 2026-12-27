"""Does what a click or enter on a row asks for: opens or closes what is there, goes into another agent or back up, or copies a command."""


def act(action):
    ui = m.s["ui"]
    if not action or action[0] not in ("open", "enter", "up", "copy"):
        return False
    if action[0] == "copy":
        return m.copy(action[1]) or True
    if action[0] == "open":
        key, is_open = action[1], ui.setdefault("open", set())
        if key in is_open:
            is_open.discard(key)
        else:
            is_open.add(key)
        return True
    path = ui.setdefault("path", [])
    if action[0] == "enter":
        path.append({"id": action[1], "top": ui.get("top", 0), "follow": ui.get("follow", True), "seen": ui.get("seen", 0)})
        ui.update(top=0, follow=True, seen=0)
    elif not path:
        return False
    else:
        last = path.pop()
        ui.update(top=last["top"], follow=last["follow"], seen=last["seen"])
    ui.update(rows_now=None, aim=None, up=False, blank=0, marked=None, picked=None, pin=None, limit=0, dirty=True)
    return True
