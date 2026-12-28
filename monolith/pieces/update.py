"""Tells when there is a new Mono, and /update brings it.
`setup --updates yes` puts this piece in, from the next start on; `setup --updates no` takes it out with all it keeps."""
import os, re, subprocess, threading, time

TOOL = True
OPTIONAL = True  # the loader takes this piece only while the store has a file with its name; here that holds the time of the last look
FOLDER = m.s["shipped"].parents[1]
NEWS = "new update dropped. /update"


def check(m):
    """A copy in the store would hide the newer ones that come with the program."""
    if "update" not in m.s["base"]:
        raise RuntimeError(f"it ships with Mono. Run this instead: {FOLDER / 'setup'}{'.cmd' * m.s['windows']} --updates yes")


def git(*words):
    """(whether it worked, what it said) for git in the folder of the program."""
    apart = {"creationflags": 0x08000000} if m.s["windows"] else {"start_new_session": True}
    done = subprocess.run(["git", "-C", str(FOLDER), *words], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120,
                          encoding="utf-8", errors="replace", env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C"}, **apart)
    return done.returncode == 0, done.stdout.strip()


def newer():
    """Whether the repository has what this folder has not. Reads its public list of branches; sends nothing about the user, no login either."""
    known, up = git("rev-parse", "--abbrev-ref", "@{u}")
    remote, _, branch = up.partition("/")
    url = git("config", f"remote.{remote}.url")[1] if known else ""
    if not re.fullmatch(r"https?://[^@\s]+", url):
        return False
    found = re.search(rf"([0-9a-f]{{40}})\srefs/heads/{re.escape(branch)}$", m.http(url.rstrip("/") + "/info/refs?service=git-upload-pack", timeout=20), re.M)
    return bool(found) and not git("merge-base", "--is-ancestor", found[1], "HEAD")[0]


def look():
    """Beside the screen, from the first picture on: looks once a day, and a few words stand on the edge of the text box for a while."""
    while not (m.s.get("ui") or {}).get("page"):
        time.sleep(0.2)
    time.sleep(1)
    while m.s["live"].get("update") is globals():  # else another version of this piece looks
        try:
            with open(m.s["home"] / "update", "r+") as file:  # never made here: it was taken out
                last, now = float(file.read() or 0), time.time()
                if due := not 0 <= now - last < 86400:
                    file.seek(0), file.truncate(), file.write(str(int(now)))
            if due and (FOLDER / ".git").exists() and newer():
                while m.s["ui"].get("say"):
                    time.sleep(0.5)
                m.s["ui"]["say"] = NEWS if m.s["ui"]["size"][0] >= 50 else "/update", time.monotonic() + 30
                m.touch()
        except FileNotFoundError:
            return
        except Exception:  # offline, refused: tomorrow again
            pass
        time.sleep(600)


def update():
    """Show what is new in Mono, and bring it after a yes."""
    if not (FOLDER / ".git").exists():
        return f"{FOLDER} is a copy without git. Move it away, then get it with git clone."
    try:
        worked, said = git("fetch", "-q")
    except FileNotFoundError:
        return "git is missing."
    except subprocess.TimeoutExpired:
        worked, said = False, "no answer"
    if not worked:
        return "The repository cannot be reached: " + said.split("\n")[-1]
    listed, said = git("log", "--format=%s", "HEAD..@{u}")
    if not listed:
        return "This copy follows no branch: " + said.split("\n")[-1]
    new = said.splitlines()
    if not new:
        return "Nothing new."
    if not git("merge-base", "--is-ancestor", "HEAD", "@{u}")[0]:
        old = git("merge-base", "--fork-point", "@{u}", "HEAD")[1] == git("rev-parse", "HEAD")[1]  # all that is here was online once
        why = "the history of Mono was written anew. You lose nothing; take the new one" if old else "this copy has commits of its own. Join them"
        return f"{len(new)} new, but {why} with: git -C {FOLDER} pull --rebase"
    files = git("diff", "--name-only", "HEAD", "@{u}")[1].splitlines()
    if m.ask("\n".join(["New in Mono:", *new[:8], *[f"and {len(new) - 8} more"] * (len(new) > 8), "", "Update?"]), ["yes", "no"]).strip().lower() not in ("yes", "y"):
        return "Nothing was changed."
    worked, said = git("merge", "--ff-only", "-q", "@{u}")  # after fetch this is git pull --ff-only, and brings just what was shown
    if not worked:
        mine = re.findall(r"^\t(.+)", said, re.M)
        return (f"Nothing was changed. Your own changes are in the way: {', '.join(mine)}. Put them aside with: git -C {FOLDER} stash -u"
                if mine else "Nothing was changed. git says: " + said)
    if (m.s.get("ui", {}).get("say") or [""])[0] in (NEWS, "/update"):
        m.s["ui"]["say"] = None
    pieces = {file.rsplit("/", 1)[1][:-3] for file in files if re.fullmatch(r"monolith/(pieces|windows)/\w+\.py", file)}
    hidden = sorted(pieces & {path.stem for path in (m.s["home"] / "pieces").glob("*.py")})
    for name in hidden:
        os.utime(m.s["home"] / "pieces" / (name + ".py"))  # told now, so the loader does not tell it again
    return "\n".join(["Updated." + " Quit, then: mono --resume" * any(file.startswith("monolith/") for file in files),
                      *[f'Your own {name} hides the new one. /m.remove("{name}") takes the new one.' for name in hidden]])


if m.s.get("screen"):
    threading.Thread(target=look, daemon=True).start()
