"""Where the chat stands. At the end it follows; anywhere else nothing on the screen moves by itself."""

NEAR = 2  # so many rows from the end still count as the end


def scroll(do, *args):
    """scroll("by", rows), "home", "end", "step" (motion), "fit" (new rows, height). State: ui["top"], ui["follow"]."""
    ui = m.s["ui"]
    if do == "by":
        aim = ui["top"] if ui.get("aim") is None else ui["aim"]
        move(ui, aim + args[0], args[0] < 0)
    elif do == "home":
        move(ui, 0, True)
    elif do == "end":
        move(ui, ui["limit"], False)
    elif do == "step" and ui.get("aim") is not None:
        gap = ui["aim"] - ui["top"]
        ui["top"] += gap if abs(gap) < 2 or abs(gap) > 500 else int(gap * 0.6)
        if ui["top"] == ui["aim"]:
            ui["aim"] = None
    elif do == "fit":
        fit(ui, *args)


def leave(ui):
    if ui["follow"]:
        ui["follow"], ui["seen"] = False, len(m.s["agent"]["items"])


def move(ui, to, up):
    """The user scrolls. Only going up on purpose leaves the end; coming near it again follows again."""
    ui["aim"], ui["blank"], ui["up"] = max(0, min(to, ui["limit"])), 0, up and ui["limit"] > 0
    settle(ui, ui["aim"])


def settle(ui, top):
    """Follow when this row on top means that the end is in view."""
    if top >= ui["limit"] - NEAR and not ui.get("up"):
        ui["follow"] = True
        if top < ui["limit"]:
            ui["aim"] = ui["limit"]
    else:
        leave(ui)


def same(old, new, way):
    """How many rows are equal, counted from the start (way 1) or from the end (-1)."""
    n, most = 0, min(len(old), len(new))
    while n < most:
        a, b = (old[n], new[n]) if way > 0 else (old[-1 - n], new[-1 - n])
        if a is not b and a != b:
            break
        n += 1
    return n


def letters(row):
    return sum(c.isalnum() for span in row["spans"] for c in span[0])


def fit(ui, rows, height):
    """Take the new rows and choose the top row, so that what is being read stays in place."""
    old, limit = ui.get("rows_now") or [], max(0, len(rows) - height)
    pin, ui["pin"] = ui.get("pin"), None
    top = ui["top"]
    if pin:  # the row that was opened or closed stays where it is
        act, at, y = pin
        places = [i for i, row in enumerate(rows) if row.get("act") == act or any(zone[2] == act for zone in row.get("zones") or ())]
        here = min(places, key=lambda i: abs(i - at), default=at)
        top, some = max(0, here - y), len(rows) - len(old)
        if some > 0 and here + min(4, some) >= top + height:  # it opened below the screen: the first of it comes into view
            top = max(0, min(here, here + min(10, height // 2, some) - height + 1))
        ui["aim"], ui["blank"] = None, max(0, top - limit)  # it may leave empty rows below for a while
    elif not ui["follow"] and old and ui.get("rows_width") != ui["width"]:  # other width: the same words on top
        before, top = sum(map(letters, old[:top])), 0
        while top < len(rows) - 1 and (before > 0 or not letters(rows[top])):
            before -= letters(rows[top])
            top += 1
    elif not ui["follow"] and old and len(old) != len(rows) and same(old, rows, 1) <= top:
        if top >= len(old) - same(old, rows, -1):  # it changed above
            shift = len(rows) - len(old)
            top = max(0, top + shift)
            if ui.get("aim") is not None:
                ui["aim"] = max(0, ui["aim"] + shift)
    ui.update(limit=limit, rows_now=rows, rows_width=ui["width"])
    if top <= limit:
        ui["blank"] = 0
    if not ui.get("blank"):
        top = min(top, limit)
    if ui.get("aim") is not None:
        ui["aim"] = min(ui["aim"], limit)
    if pin or not ui["follow"]:
        settle(ui, top if ui.get("aim") is None else ui["aim"])
    if ui["follow"]:
        if not old or limit - top > height:
            top, ui["aim"] = limit, None
        elif limit > top:
            ui["aim"] = limit
    ui["top"] = top
