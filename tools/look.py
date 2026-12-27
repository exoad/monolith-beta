#!/usr/bin/env python3
"""Read and judge real chats: look.py [ID|last] [--full] [--follow] [--picture OUT.png]. It never writes into the home."""
import argparse, builtins, difflib, html, json, os, re, subprocess, sys, tempfile, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
HARNESS = "[from the harness"
SCREEN = ("transcript", "group", "entry", "mention", "thought", "window", "tail", "shape", "detail", "markdown", "highlight", "wrap", "cells", "short", "draw", "theme", "outcome")
NUMBERS, TEXTS = ("seconds", "started", "version"), ("kind", "text", "tool", "event", "call", "note", "code", "output", "result", "latest", "signature", "source")


exec((ROOT / "monolith/pieces/tail.py").read_text(), TAIL := {})


def print(*texts, **how):
    """A chat holds whatever a program has printed; none of it may act on the terminal."""
    builtins.print(*(TAIL["clean"](text) for text in texts), **how)


# ---- reading ----

def clean(item, n):
    """An item with the types that the program writes, whatever the file holds."""
    if not isinstance(item, dict) or not isinstance(item.get("kind"), str):
        return None
    item = dict(item)
    for key in NUMBERS:
        item[key] = item.get(key) if isinstance(item.get(key), (int, float)) else 0
    for key in TEXTS:
        item[key] = item[key] if isinstance(item.get(key), str) else ""
    item["n"] = item["n"] if isinstance(item.get("n"), int) else n
    item["calls"] = [{**c, **{k: str(c.get(k) or "") for k in ("call", "name", "result", "output", "latest")}}
                     for c in item.get("calls") or [] if isinstance(c, dict)] if isinstance(item.get("calls"), list) else []
    if item["kind"] != "done":
        item["running"] = False
    return item


def read(path):
    """(head, events, broken lines); an event is ("item", item), ("message", message) or ("shortened", count)."""
    head, events, broken, seen = {}, [], 0, set()
    for n, line in enumerate(path.read_bytes().decode("utf-8", "replace").split("\n")):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
            if not isinstance(row, dict):
                broken += 1
            elif "item" in row:
                item = clean(row["item"], n)
                broken += item is None
                events += [("item", item)] if item else []
            elif "message" in row or "messages" in row:
                new = row["messages"] if "messages" in row else [row["message"]]
                events += [("shortened", len(new))] if "messages" in row else []
                for message in new:
                    key = json.dumps(message, sort_keys=True)
                    if "message" in row or key not in seen:
                        events.append(("message", dict(message)))
                    seen.add(key)
            elif "title" in row:
                head = row
        except (ValueError, TypeError):
            broken += 1
    return head, events, broken


def items_of(events):
    return [value for what, value in events if what == "item"]


def made_tools(home, source, items):
    """The tools an agent made: those of this chat and those stored in the home. A recorded call of another name
    is a shipped tool or a program that the code ran."""
    stored = {p.stem for p in (home / "pieces").glob("*.py")} - {p.stem for p in (source / "monolith" / "pieces").glob("*.py")}
    return stored | {i["tool"] for i in items if i["kind"] == "try" and i.get("made")}


def used(item, tools):
    return [c for c in item["calls"] if c["name"] in tools]


def refused(item):
    return not item.get("ok") and item["result"].strip(" .").endswith("not run")


def failed(item):
    return item["kind"] == "try" and not item.get("ok") and not refused(item) and item["result"] != "stopped"


def total(items):
    done = [i["seconds"] for i in items if i["kind"] == "done"]
    return sum(done) if done else sum(i["seconds"] for i in items)


def listing(home, paths):
    print(f"{'id':22} {'when':12} {'turns':>5} {'made':>4} {'fail':>4} {'sec':>6}  first message   ({home})")
    for path in paths:
        try:
            head, events, broken = read(path)
        except OSError as error:
            print(f"{path.stem:22} cannot be read: {error.strerror}")
            continue
        items = items_of(events)
        when = head.get("when") if isinstance(head.get("when"), (int, float)) else path.stat().st_mtime
        title = " ".join(str(head.get("title") or next((i["text"] for i in items if i["kind"] == "user"), "")).split())
        print(f"{path.stem:22} {time.strftime('%m-%d %H:%M', time.localtime(when)):12} "
              f"{sum(i['kind'] == 'user' for i in items):5} {sum(i.get('event') == 'made' for i in items):4} "
              f"{sum(map(failed, items)):4} {total(items):6.0f}  {title[:60]}" + (f"  [{broken} damaged lines]" if broken else ""))


# ---- as text ----

def shorten(text, full, lines=8):
    rows = str(text).rstrip().split("\n")
    if not full:
        if len(rows) > lines:
            rows = rows[:lines // 2] + [f"… {len(rows) - lines} lines left out …"] + rows[-(lines // 2):]
        rows = [r if len(r) <= 160 else r[:150] + f"… ({len(r)} chars)" for r in rows]
    return "\n".join("      | " + r for r in rows)


def say(what, value, full):
    """One event as text, or None if there is nothing to tell."""
    if what == "shortened":
        return f"\n  PROGRAM shortened the conversation; {value} messages are left"
    if what == "message":
        text = str(value.get("content") or "")
        if value.get("role") == "user" and text.startswith(HARNESS):
            return "\n  PROGRAM told the model:\n" + shorten(text, full)
        return "\n  PROGRAM: a tool call was not run: " + text if text.startswith(("Not run: the user", "The arguments ")) else None
    kind, seconds = value["kind"], value["seconds"]
    if kind == "user":
        return f"\n{'=' * 70}\nUSER: {value['text']}"
    if kind == "thought":
        return f"\n  thought {seconds:.1f}s\n" + shorten(value["text"], full, 4)
    if kind == "text":
        return f"\nANSWER ({seconds:.1f}s):\n{value['text']}"
    if kind == "notice":
        return f"\n  PROGRAM {'ERROR' if value.get('error') else 'notice'}: {value['text']}"
    if kind == "done":
        files = ", ".join(str(f.get("path")) for f in value.get("files") or [] if isinstance(f, dict))
        return (f"\n  -- turn ended after {seconds:.1f}s" + (", stopped by the user" if value.get("stopped") else "")
                + (f"; still running: {value['running']}" if value.get("running") else "") + (f"; files: {files}" if files else ""))
    if kind != "try":
        return f"\n  {kind}: {value['text']}"
    how = "GATE" if refused(value) else "ok" if value.get("ok") else "STOPPED" if value["result"] == "stopped" else "FAILED"
    tool = f"  [{value['event']} {value['tool']} v{value['version']:.0f}]" if value["event"] in ("made", "improved", "used") else ""
    out = [f"\n  TRY {value['note'] or '(no note)'}{tool}\n    {value['call']}\n    -> {how} ({seconds:.1f}s): {value['result']}"]
    for call in value["calls"]:
        ok = "ok" if call.get("ok") else "FAILED"
        if call["name"] == "ask":
            out.append(f"    PROGRAM asked: {call['call']}\n      answered: {call['output'] or call['result']}")
        else:
            out.append(f"      . {call['call'][:None if full else 150]} -> {ok}: {call['result']}")
            if full and call["output"]:
                out.append(shorten(call["output"], full))
    if value["code"]:
        out.append("    code:\n" + shorten(value["code"], full))
    if value["output"]:
        out.append("    output:\n" + shorten(value["output"], full))
    return "\n".join(out)


def judge(events, tools):
    items = items_of(events)
    tries = [i for i in items if i["kind"] == "try"]
    done = [i for i in items if i["kind"] == "done"]
    running = sum(i["seconds"] for i in tries)
    streamed = sum(i["seconds"] for i in items if i["kind"] in ("thought", "text"))
    rounds = sum(what == "message" and v.get("role") == "assistant" for what, v in events)
    repeats, earlier, made, again = [], [], set(), 0
    for i in items:
        if i["kind"] == "user":
            earlier = []
        if i["kind"] != "try":
            continue
        text = i["code"] or i["call"]
        if any(difflib.SequenceMatcher(None, old, text, autojunk=False).ratio() > 0.8 for old in earlier):
            repeats.append(i)
        earlier.append(text)
        again += (i["event"] == "used") + len(used(i, tools))
        made |= {i["tool"]} if i["event"] in ("made", "improved") else set()
    empty = [i for i in tries if i.get("ok") and (i["result"].strip(" .") in ("", "True", "ok", "None", "done")
                                                  or i["result"].rstrip().endswith(":"))]
    slow = [i for i in items if i["kind"] in ("try", "thought", "text") and i["seconds"] > 20]
    lines = [f"turns {sum(i['kind'] == 'user' for i in items)}, model rounds {rounds}, tries {len(tries)}",
             (f"seconds: {total(items):.0f} in turns; {running:.0f} running; {max(0, total(items) - running):.0f} waiting for the model"
              if done else f"seconds: {running:.0f} running; no turn has ended, so the wait for the model is unknown")
             + f" ({streamed:.0f} of it streaming thoughts and text)",
             f"runs without a tool: {sum(i['tool'] == 'python' and not i.get('made') and not used(i, tools) for i in tries)}",
             f"near-equal repeats: {len(repeats)}",
             f"tools: {sum(i['event'] == 'made' for i in tries)} made, {sum(i['event'] == 'improved' and not i.get('same') for i in tries)} improved, "
             f"{again} uses" + (f" ({', '.join(sorted(made))})" if made else ""),
             f"held back by gates: {sum(map(refused, tries))}, not allowed: "
             f"{sum(c['result'].startswith('not allowed') for i in tries for c in i['calls'])}, "
             f"model or program errors: {sum(i['kind'] == 'notice' and bool(i.get('error')) for i in items)}"]
    for label, found, show in (("tries that failed", [i for i in tries if failed(i)], lambda i: i["result"]),
                               ("endings that say nothing", empty, lambda i: repr(i["result"])),
                               ("took over 20 s", slow, lambda i: f"{i['kind']} {i['seconds']:.0f}s")):
        lines.append(f"{label}: {len(found)}")
        lines += [f"  - {(i.get('note') or i.get('call') or i['kind'])[:70]}: {show(i)}" for i in found]
    return "\n\nJUDGEMENT\n" + "\n".join(lines)


def follow(find, full):
    path, shown = None, 0
    while True:
        newest = find()
        if newest != path:
            path, shown = newest, 0
            if path:
                print(f"\n### {path.stem}", flush=True)
        if path:
            data = read(path)[1]
            for what, value in data[shown:]:
                if (text := say(what, value, full)) is not None:
                    print(text, flush=True)
            shown = len(data)
        time.sleep(0.5)


# ---- as the user saw it ----

def program(source, home, stored, items, cwd):
    """A small `m` with the program's screen pieces, loaded as they are asked for, holding this chat."""
    spaces = {}

    class M:
        def piece(self, name):
            if name not in spaces:
                own, path = home / "pieces" / (name + ".py"), source / "monolith" / "pieces" / (name + ".py")
                for path in ([own] if stored and name in SCREEN and own.is_file() else []) + [path]:
                    space = {"m": self, "__name__": "piece." + name}
                    try:
                        exec(compile(path.read_text(), str(path), "exec"), space)
                        break
                    except Exception as error:
                        if path != own:  # a broken stored piece is skipped, as the program does
                            raise
                        print(f"the stored {name} is skipped: {error}", file=sys.stderr)
                spaces[name] = space
            return type("Piece", (), {k: staticmethod(v) if callable(v) else v for k, v in spaces[name].items()})

        def __getattr__(self, name):
            return getattr(self.piece(name), name)

    m = M()
    sources = {i["tool"]: i["source"] for i in items if i["source"]}
    m.s = {"home": home, "ui": {"open": set(), "tick": 0}, "source": sources, "live": {}, "tools": sorted(sources),
           "agent": {"items": items, "busy": False, "cwd": cwd, "id": "look"}}
    return m


def chat(m, width, opened):
    """The rows of the chat; an item that cannot be drawn is left out and named."""
    agent = m.s["agent"]
    try:
        rows = m.transcript(width)
    except Exception:
        good = []
        for item in agent["items"]:
            agent["items"] = [item]
            try:
                m.transcript(width)
                good.append(item)
            except Exception as error:
                print(f"left out, cannot be drawn: {item['kind']} {item['n']} ({type(error).__name__}: {error})", file=sys.stderr)
        agent["items"] = good
        rows = m.transcript(width)
    while opened:
        keys = {row["act"][1] for row in rows if row.get("act") and row["act"][0] == "open"} - m.s["ui"]["open"]
        if not keys:
            break
        m.s["ui"]["open"] |= keys
        rows = m.transcript(width)
    return rows


def screen(m, cols, opened):
    """The chat on a grid of cells, placed as the frame places it."""
    left, width = 0, max(8, cols)
    rows = chat(m, width, opened)
    grid = m.draw("grid", cols, len(rows))
    for y, row in enumerate(rows):
        if row.get("bg"):
            m.draw("fill", grid, left, y, width, 1, row["bg"])
        for span in row["spans"]:
            x = left if span is row["spans"][0] else x
            x = m.draw("put", grid, x, y, span[0], span[1], span[2] if len(span) > 2 else None, left + width)
    return grid


def css(codes, cache={}):
    """(ink, ground, more) of an escape sequence of the program; without a ground the terminal's #282828 shows."""
    if codes not in cache:
        words, ink, ground, more, i = codes[2:-1].split(";"), "#d8d8d8", "#282828", "", 0
        while i < len(words):
            if words[i] in ("38", "48") and words[i + 1] == "2":
                color = "#%02x%02x%02x" % tuple(map(int, words[i + 2:i + 5]))
                ink, ground = (color, ground) if words[i] == "38" else (ink, color)
                i += 4
            else:
                more += {"1": "font-weight:bold;", "3": "font-style:italic;", "4": "text-decoration:underline;"}.get(words[i], "")
                ink, ground = (ground, ink) if words[i] == "7" else (ink, ground)
            i += 1
        cache[codes] = ink, ground, more
    return cache[codes]


def page(m, grid):
    table, pen, out = m.theme(), m.piece("draw").pen, []
    for row in grid:
        line = []
        for x, (char, style, surface) in enumerate(row):
            if not char:
                continue
            ink, ground, more = css(pen(style, surface, table, 24))
            size = 2 if x + 1 < len(row) and row[x + 1][0] == "" else 1
            back = ground
            if char in "▄▀":  # drawn, so that the half row meets its neighbour exactly
                top, low = (ground, ink) if char == "▄" else (ink, ground)
                back, char = f"linear-gradient({top} 50%,{low} 50%)", " "
            line.append(f'<i style="width:{8 * size}px;color:{ink};background:{back};{more}">{html.escape(char)}</i>')
        out.append("<div>" + "".join(line) + "</div>")
    return out


def picture(m, out, cols, opened):
    grid = screen(m, cols, opened)
    rows, per = page(m, grid), 2400 // 17
    style = ("<meta charset=utf-8><style>body{margin:0;background:#282828;font:13.29px Menlo,monospace}div{display:flex;height:17px}"
             "i{font-style:normal;line-height:17px;white-space:pre;flex:none}</style>")
    made = []
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as folder:
        for n, start in enumerate(range(0, len(rows), per)):
            part = rows[start:start + per]
            target = out if not n else out.with_name(f"{out.stem}-{n + 1}{out.suffix}")
            source = Path(folder) / "page.html"
            source.write_text(style + "".join(part))
            target.unlink(missing_ok=True)
            done = subprocess.run([CHROME, "--headless", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=1",
                                   f"--user-data-dir={folder}/chrome", f"--window-size={max(500, cols * 8)},{len(part) * 17}",
                                   f"--screenshot={target}", source.as_uri()], capture_output=True, text=True, timeout=60)
            if not target.exists():
                raise SystemExit("Chrome made no picture: " + done.stderr[-500:])
            target.with_suffix(".html").write_text(style + "".join(part))
            made.append(target)
    return made


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("id", nargs="?", help="a session id, a part of one, or last")
    parser.add_argument("--home", type=Path, default=Path(os.environ.get("MONOLITH_HOME") or "~/.monolith"))
    parser.add_argument("--source", type=Path, help="the copy of the program to draw with and to know its tools")
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--follow", action="store_true")
    parser.add_argument("--picture", type=Path, metavar="OUT.png")
    parser.add_argument("--cols", type=int, default=100)
    parser.add_argument("--open", action="store_true", help="in the picture, open everything")
    args = parser.parse_args(argv)
    home = args.home.expanduser().resolve()

    def newest():
        return sorted((home / "sessions").glob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)

    def find():
        paths = newest()
        if args.id in (None, "last"):
            return paths[0] if paths else None
        found = [p for p in paths if args.id == p.stem] or [p for p in paths if args.id in p.stem]
        if len(found) != 1:
            raise SystemExit(f"{len(found)} sessions match {args.id!r} in {home}")
        return found[0]

    if args.follow:
        return follow(find, args.full)
    if not args.id and not args.picture:
        return listing(home, newest())
    path = find()
    if not path:
        raise SystemExit(f"there are no sessions in {home}")
    head, events, broken = read(path)
    source = (args.source or ROOT).expanduser().resolve()
    if args.picture:
        out = args.picture.expanduser().resolve().with_suffix(".png")
        if out.is_relative_to(home):
            raise SystemExit("the picture must not be written into the home")
        m = program(source, home, not args.source, items_of(events), str(head.get("cwd") or os.getcwd()))
        print(*picture(m, out, args.cols, args.open), sep="\n")
        return
    print(f"session {path.stem}  {head.get('cwd', '')}" + (f"  [{broken} damaged lines skipped]" if broken else ""))
    for what, value in events:
        if (text := say(what, value, args.full)) is not None:
            print(text)
    print(judge(events, made_tools(home, source, items_of(events))))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except BrokenPipeError:
        os.dup2(os.open(os.devnull, os.O_WRONLY), 1)
