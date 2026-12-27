"""Makes an agent: plain data, no code."""
import os, time


def new_agent(resume=None, show=None):
    """Start an empty agent, or continue a saved session, and show it; one that an agent's code starts takes no chat away, unless show=True."""
    show = getattr(m.s["local"], "agent", None) in (None, m.s.get("user")) if show is None else show
    try:
        folder = os.getcwd()
    except FileNotFoundError:
        raise m.piece("model").fail("This folder no longer exists. Go to another folder and start again.") from None
    agent = {"id": time.strftime("%Y%m%d-%H%M%S-") + os.urandom(2).hex(), "cwd": folder,
             "model": m.config()["model"], "busy": False, "started": 0.0, "percent": 0, "queue": [], "items": [],
             "question": None, "messages": [], "asks": [], "notes": [], "space": {}, "tries": 0, "stop": False,
             "procs": [], "children": [], "child": not show, "saved": [0, 0], "allowed": {},
             "touched": {}, "named": {}, "ran": {}, "versions": {name: len(m.history(name)) + 1 for name in m.s["tools"]}}
    if resume:
        m.piece("session").load(agent, resume)
    if show:
        m.s["agent"] = agent
        if (m.s["home"] / "kept").exists():
            m.kept()  # what is too old goes
        pending, m.s["pending"] = m.s["pending"], []
        for text, error in pending:
            m._notice(text, error)
        m.touch()
    return agent
