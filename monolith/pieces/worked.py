"""Knows whether a function that the agent defined in python has ever come to its end, so that one that only failed is not kept."""
import inspect, sys


def follow(fn, agent):
    """Watch the runs of a function that was just defined. What was known of a good one before does not count for this one."""
    code, runs = getattr(inspect.unwrap(fn), "__code__", None) if callable(fn) else None, agent.setdefault("runs", {})
    if not code or not hasattr(sys, "monitoring"):  # before Python 3.12 nothing is known, and all is kept
        return
    mon, codes = sys.monitoring, m.s.setdefault("followed", {})
    if mon.get_tool(4) is None:
        mon.use_tool_id(4, "monolith")
    if mon.get_tool(4) != "monolith":
        return
    for event, ok in ((mon.events.PY_START, False), (mon.events.PY_RETURN, True), (mon.events.PY_YIELD, True)):
        mon.register_callback(4, event, lambda code, *_, ok=ok: m.piece("worked").seen(code, ok))
    if runs.get(code.co_name):
        del runs[code.co_name]
    codes[code] = runs
    mon.set_local_events(4, code, mon.events.PY_START | mon.events.PY_RETURN | mon.events.PY_YIELD)


def seen(code, ok):
    """It begins, or it comes to its end. Once is enough of each."""
    runs = m.s["followed"].get(code)
    if runs is not None:
        runs[code.co_name] = ok or runs.get(code.co_name, False)
    return sys.monitoring.DISABLE


def worked(fn, agent):
    """False if a function ran and every run failed; True if one came to its end; None if it did not run."""
    code = getattr(inspect.unwrap(fn), "__code__", None) if callable(fn) else None
    return agent.get("runs", {}).get(code.co_name) if code else None
