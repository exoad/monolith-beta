"""Keeps a copy of each older file before the agent's work deletes or overwrites it: in kept/CHAT/TIME + its old path."""
import filecmp, glob, os, pathlib, re, shlex, shutil, time

SKIP = re.compile(r"/(node_modules|__pycache__|\.venv|\.cache|Caches)/")


def mark(path):
    """What tells one state of a file from another; None if there is no regular file."""
    return m.piece("watch").stamp(path) if os.path.isfile(path) and not os.path.islink(path) else None


def same(one, other):
    return bool(mark(one) and mark(other)) and filecmp.cmp(one, other, False)


def older(full):
    """True for a file from before this message, unless the agent has made it, or left it as it is now, earlier in this chat."""
    now, own = mark(full), m.s["agent"].setdefault("own", {}).get(full)
    turn = time.time() - time.monotonic() + m.s["local"].agent["started"]
    return bool(now) and own not in (now, True) and min(getattr(os.lstat(full), "st_birthtime", 0), now[1] / 1e9) < turn + 0.05 * m.s["windows"]  # its clock goes in steps of 16 ms


def clone(full, place, most=2e8):  # bytes, for a system where it is not free
    import ctypes
    libc = None if m.s["windows"] else ctypes.CDLL(None)
    if hasattr(libc, "clonefile") and libc.clonefile(os.fsencode(full), os.fsencode(place), 0) == 0:
        return  # macOS
    if os.path.getsize(full) > most:
        raise OSError("it is too large")
    shutil.copy2(full, place)


def inner(full):
    """An old path as it stands in a copy. On Windows C:\\a is \\C\\a there, and \\\\server\\share is \\UNC\\server\\share."""
    drive, rest = os.path.splitdrive(full)
    return full if not drive else os.sep + (drive[0] + rest if drive[1:] == ":" else "UNC" + full[1:])


def outer(part):
    """The old path again."""
    return part if not m.s["windows"] else os.sep + part[4:] if part[1:5] == "UNC" + os.sep else part[1:2] + ":" + part[2:]


def keep(full, link=False):
    """Copy an older file to the store; with link, for a file that is about to be deleted, it only gets another name there."""
    item, now, root = m.s["local"].item, mark(full), os.path.realpath(m.s["home"])
    copies, aside = item.setdefault("copies", {}), (root + os.sep, os.path.realpath(m.s["temp"]) + os.sep)
    if not older(full) or (full, now) in copies or full.startswith(aside) or SKIP.search(full.replace(os.sep, "/")) or not m.config().get("kept", True):
        return
    try:
        if "store" not in item or os.path.lexists(item["store"] + inner(full)):
            item["store"] = os.path.join(root, "kept", m.s["agent"]["id"], str(time.time_ns() // 1000))
        os.makedirs(os.path.join(root, "kept"), 0o700, exist_ok=True), os.makedirs(os.path.dirname(item["store"] + inner(full)), exist_ok=True)
        (os.link if link and os.stat(full).st_dev == os.stat(root).st_dev else clone)(full, item["store"] + inner(full))
        copies[full, now] = item["store"] + inner(full)
    except OSError as error:
        m.piece("guard").need("change or delete files without a copy", f"Change or delete {full}? No copy can be kept: {error}")


def python(event, args):
    """Python is about to open a file for writing, or to move, copy, delete or empty one; called in the audit hook."""
    at, item, own = m.piece("guard").path_at, m.s["local"].item, m.s["agent"].setdefault("own", {})
    here = lambda path: os.path.join(os.path.realpath(os.path.dirname(path)), os.path.basename(path))
    if event in ("open", "os.truncate"):
        keep(full := os.path.realpath(os.fsdecode(args[0])))
        own[full] = own.get(full) is not False  # moved to another disk is written anew, and still not the agent's
    elif event == "os.remove":
        keep(here(at(*args[:2])), True)
    elif event in ("os.rename", "shutil.move", "shutil.copyfile"):
        source, target = [here(at(path, fd)) for path, fd in zip(args[:2], args[2:] if event == "os.rename" else (None, None))]
        target = os.path.join(target, os.path.basename(source)) if event == "shutil.move" and os.path.isdir(target) else target
        a, b = mark(source), mark(target)
        if a and b and a[2] != b[2]:
            if b[0] and older(source) and older(target) and not same(source, target):
                raise FileExistsError(f"{os.path.relpath(target)} already exists and is another file; nothing was moved. Choose another name or ask.")
            keep(target, event == "os.rename")
        if event != "shutil.copyfile":
            item["named"] = {source: a, target: b, **item.get("named", {})}
            own[target] = not older(source) and a


def program(reader):
    """A shell command is about to run: keep the files that it names, and what is in the folders that it deletes."""
    named = m.s["local"].item.setdefault("named", {})
    for full in map(os.path.realpath, filter(None, reader.named)):
        named.setdefault(full, mark(full)), keep(full)
        for place in [os.path.join(top, name) for top, _, names in os.walk(full) for name in names] if full in reader.deleted else ():
            keep(place, True)


def tell():
    """The try is over: drop the copies that were not needed, and print what the others are."""
    item, agent, home = m.s["local"].item, m.s["agent"], os.path.realpath(m.s["local"].agent["cwd"]) + os.sep
    copies, named, store, own = item.pop("copies", {}), item.pop("named", {}), item.pop("store", ""), agent.setdefault("own", {})
    tops, was = {top for full in copies and named for top in (full, os.path.dirname(full))}, set(named.values())
    there = {mark(path) for top in tops for path in glob.glob(glob.escape(top) + "/*")}  # where moved files are now
    for full in [*named, *(full for full, state in own.items() if state is True)]:
        if (new := mark(full)) not in was and (full, new) not in copies and own.get(full) is not False:
            own[full] = new
    agent["own"], lost = {full: state for full, state in own.items() if isinstance(state, tuple)}, {}
    for (full, old), place in copies.items():
        if mark(full) == old or old in there or same(full, place):
            os.unlink(place)
        else:
            lost.setdefault("changed" if mark(full) else "deleted", []).append(full)
    if every := sum(lost.values(), []):
        agent["copies"] = agent["id"]
        print(" and ".join(f"{len(some)} older file{'s' * (len(some) > 1)} {word}" for word, some in lost.items()) + ": "
              + ", ".join(full.removeprefix(home) for full in every[:8]) + ", …" * (len(every) > 8)
              + f"; copies are in {store}{inner(home[:-1]) if os.path.isdir(store + inner(home)) else ''}")


def blocked(target, place):
    """What stands in the way of a file: another file, or one that has the name of a folder above it."""
    above = next((top for top in map(str, pathlib.Path(target).parents) if os.path.lexists(top)), os.sep)
    return above if not os.path.isdir(above) else target if os.path.lexists(target) and not same(target, place) else None


def kept(text=None):
    """List what is kept, or bring back the files under this folder whose old path contains text; delete what is too old or too much."""
    root, setting, size, back, said = os.path.realpath(m.s["home"] / "kept"), m.config().get("kept", [14, 5]), 0, {}, []
    days, most = setting if isinstance(setting, list) else (setting, 5)
    here, others, homes = os.path.realpath("."), {}, {row["id"]: os.path.realpath(row["cwd"]) for row in m.sessions()}
    tries = sorted(glob.glob(os.path.join(glob.escape(root), "*", "*")), key=os.path.basename, reverse=True)
    for folder in tries:
        files, chat = sorted(os.path.join(top, name) for top, _, names in os.walk(folder) for name in names), folder.split(os.sep)[-2]
        size, when = size + sum(os.lstat(place).st_size for place in files), int(os.path.basename(folder)) / 1e6
        if not files or time.time() - when > days * 86400 or size > most * 1e9 and folder != tries[0]:
            shutil.rmtree(folder)
            continue
        old = [outer(place[len(folder):]) for place in files]
        top = homes.get(chat, "/")
        top = top if all(path.startswith(top + os.sep) for path in old) else os.path.commonpath(map(os.path.dirname, old)) if len({os.path.splitdrive(path)[0] for path in old}) == 1 else ""
        if text is None:
            names = ", ".join(os.path.relpath(path, top) if top else path for path in old[:3]) + ", …" * (len(old) > 3)
            said.append(f"{time.strftime('%d %b %H:%M', time.localtime(when))}  {m.piece('guard').short(top)}  {len(old)} file{'s' * (len(old) > 1)}: {names}")
        for place, path in zip(files, old) if text else ():
            if path in back or path in others or text != chat and text not in path:
                continue
            if text != chat and not path.startswith(here.rstrip(os.sep) + os.sep):
                others[path] = m.piece("guard").short(top)
                continue
            target = path
            while stop := blocked(target, place):  # nothing is overwritten
                target = "{0} (kept){1}".format(*os.path.splitext(stop)) + target[len(stop):]
            try:
                os.makedirs(os.path.dirname(target), exist_ok=True)
                os.path.lexists(target) or clone(place, target, 1e18), os.unlink(place), back.update({path: target})
            except OSError as error:
                raise m.piece("model").fail(f"{target} could not be brought back: {error.strerror or error}. Its copy is still kept.") from None
    if text is None:
        return "\n".join([*said, "", f"To bring files back, type mono restore and a part of the name, such as: mono restore {shlex.quote(os.path.basename(old[0]))}"]
                         if said else ["No copies are kept."])
    count = lambda some: f"{len(some)} file" + ("s are" if len(some) > 1 else " is")
    said = [*(os.path.relpath(path, here) if path.startswith(here) else path for path in back.values()), f"{count(back)} back." if back else f"Nothing here matches {text}."]
    said += ["What has (kept) in its name stands beside something newer."] * (list(back) != list(back.values()))
    said += [f"{count(others)} not brought back, from other folders: {', '.join(sorted(set(others.values())))}. Go there and type the same."] * bool(others)
    return "\n".join(said)
