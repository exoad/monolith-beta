"""One turn: a message from the user until its answer is complete."""
import time


def trouble(agent, text):
    agent["failed"] = True
    m.touch({"kind": "notice", "text": text, "error": True}, agent)


def end(agent):
    """Close the turn: what it changed, what still runs."""
    stopped, agent["stop"] = agent["stop"], False
    left = m.piece("programs").table()
    if not agent["child"]:
        m.s["left"] = {pid for pid, _ in left}
    m.touch({"kind": "done", "seconds": time.monotonic() - agent["started"], "stopped": stopped,
             "running": [] if agent["child"] else m.programs(), "files": m.piece("watch").files(agent),
             "kept": agent.pop("copies", None)}, agent)
    if not agent["child"]:
        m.session(agent)


def turn(agent, text):
    """Run loop steps until the reply is complete, and again for messages that came during the last one."""
    agent.update(busy=True, stop=agent["busy"] and agent["stop"])  # it may have been stopped before it began
    agent["queue"].insert(0, text)
    while True:
        agent.update(failed=False, started=time.monotonic(), touched={}, named={},
                     last=[], told=set(), stale=0)
        try:
            while m.loop_step(agent):
                pass
        except Exception as error:
            trouble(agent, str(error) or type(error).__name__)
        try:
            end(agent)
        except Exception as error:  # such as a full disk: the program goes on
            trouble(agent, f"This chat could not be saved: {error}")
        with m.s["lock"]:
            if not agent["queue"]:
                agent["busy"] = False
                m.touch()
                return
