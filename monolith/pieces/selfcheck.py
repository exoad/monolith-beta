"""Tries a whole small session against a scripted model, to test a change before it goes live."""
import io, json, os, sys, tempfile, traceback, urllib.request
from pathlib import Path

LOOK = '''x = sh("echo hello")
assert x.strip() == "hello" and x.ok
write("a.txt", "one\\n")
replace("a.txt", "one", "two")
assert read("a.txt") == "two\\n"'''
TOOL_1 = 'def zz_check(path):\n    """Checks."""\n    raise ValueError("not yet")\n'
TOOL_2 = 'def zz_check(path):\n    """Checks."""\n    return json.dumps(read(path))\n'
SCRIPT = [("python", {"code": LOOK, "note": "look"}), ("python", {"code": TOOL_1}), ("make", {"name": "zz_check", "note": "first"}),
          ("zz_check", {"path": "a.txt"}), ("python", {"code": TOOL_2}), ("make", {"name": "zz_check", "note": "json"}),
          ("zz_check", {"path": "a.txt", "note": "again"}), "all good"]


class Scripted:
    """Stands in for the network. No socket, so it works in any sandbox."""

    def __init__(self):
        self.asked = 0

    def __call__(self, request, *args, **kwargs):
        step = SCRIPT[min(self.asked, len(SCRIPT) - 1)]
        self.asked += 1
        delta = {"content": step} if isinstance(step, str) else {"tool_calls": [
            {"index": 0, "id": f"c{self.asked}", "function": {"name": step[0], "arguments": json.dumps(step[1])}}]}
        return io.BytesIO(("data: " + json.dumps({"choices": [{"delta": delta}]}) + "\n\ndata: [DONE]\n\n").encode())


def session_check():
    urllib.request.OpenerDirector.open = Scripted()
    m.config({"model": "check", "models": {"check": {"base_url": "http://check/v1", "model": "check",
                                                     "context": 100000}}})
    agent = m.new_agent()
    m.turn(agent, "check")
    tries = [i for i in agent["items"] if i["kind"] == "try" and (i["made"] or i["code"] == LOOK)]
    wrong = [i["text"] for i in agent["items"] if i["kind"] == "notice" and i["error"]]
    assert not wrong, wrong[-1]
    found = [(t["tool"], t["event"], t["ok"], t["version"]) for t in tries]
    assert found == [("python", "ran", True, 0), ("zz_check", "made", True, 1), ("zz_check", "used", False, 1),
                     ("zz_check", "improved", True, 2), ("zz_check", "used", True, 2)], agent["items"]
    assert tries[0]["calls"][2]["diff"]["add"] == 1 and tries[3]["change"], "no diff"
    assert tries[2]["result"] == "not yet" and tries[4]["call"] == 'zz_check("a.txt")', tries
    assert [i["kind"] for i in agent["items"][-2:]] == ["text", "done"] and not agent["busy"]
    assert agent["items"][-1]["files"][0]["path"] == "a.txt" and m.sessions()[0]["title"] == "check"
    assert m.new_agent(resume=agent["id"])["messages"] == agent["messages"], "the session did not come back"
    m.compact(agent)
    m.save_draft("x")
    assert m.load_draft() == "x"
    m.edit("zz_check", "Checks.", "Checks more.")
    assert m.zz_check.__doc__ == "Checks more."
    m.undo("zz_check")
    assert "Checks more." not in m.show("zz_check") and "zz_check" in m.s["tools"]
    m.remove("zz_check")
    m.set_model("check")


def selfcheck():
    """Returns 0 when making tools, a reply and a drawn screen all work; touches only a folder of its own."""
    if not m.checking():  # in a living program it would take the place of the model and the chat
        return m._selfcheck("selfcheck", m.s["source"]["selfcheck"]) or 0
    folder, home = os.getcwd(), m.s["home"]
    with tempfile.TemporaryDirectory() as own:
        try:
            m.s["home"] = Path(own).resolve() / "home"
            os.chdir(own)
            assert not m.s["skipped"], m.s["skipped"]
            session_check()
            m.selfdraw()
        except Exception:
            traceback.print_exc(limit=-6, file=sys.stderr)
            return 1
        finally:
            os.chdir(folder)
            m.s["home"] = home
    return 0
