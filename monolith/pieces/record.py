"""Records the calls that a try makes, as they run."""
import time


def record(name, fn, args, kwargs):
    """Run fn; the outermost call is written down on the try."""
    local = m.s["local"]
    if local.call is not None:
        return fn(*args, **kwargs)
    call = {"call": m.piece("attempt").written(name, args, kwargs), "name": name, "result": "", "ok": True,
            "running": True, "output": "", "latest": "", "diff": None, "started": time.monotonic(),
            "seconds": 0, "memory": None}
    local.call = call
    local.item["calls"].append(call)
    made = m.is_made(name)
    if made:
        used = m.piece("proof").use(name, args, kwargs)
    m.touch()
    try:
        value = fn(*args, **kwargs)
        call["ok"], call["result"] = m.outcome(value)
        call["shape"] = m.shape(value)
        text = "" if value is None else str(value)
        call["output"], call["lines"] = m.piece("attempt").capped(text, 20000), len(text.splitlines())
        return value
    except BaseException as error:
        call["ok"] = False
        call["result"] = getattr(error, "words", None) or m.piece("outcome").plain(f"{type(error).__name__}: {error}")
        raise
    finally:
        m.piece("watch").settle(call)
        local.call = None
        call.update(running=False, seconds=time.monotonic() - call["started"])
        if made:
            m.piece("proof").ended(used, call["ok"], call["result"], local.agent)
        m.touch()
