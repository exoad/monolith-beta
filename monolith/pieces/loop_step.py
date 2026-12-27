"""One step of the loop: ask the model, run what it wants to run."""
import time


def reply(agent):
    """The model's next message. Too long means shorten. What may pass, such as a server that is still loading its model,
    is tried again for a minute; a limit for each minute, that others may use up too, for some minutes, as the server says;
    anything else that goes wrong after a tool call, once."""
    begun, waits, shortened, again, notice, turns = time.monotonic(), [2, 4, 8, 16, 30], 0, False, None, [10, 20, 40, 60, 60, 60]
    while True:
        problem, failed = m.piece("model").fail("The model gave an empty answer twice. Send a message to go on."), False
        try:
            message = m.model(agent, [{"role": "system", "content": m.prompt(agent)}] + agent["messages"], m.offer(agent))
            if message.get("content") or message.get("tool_calls") or agent["stop"]:
                if notice:
                    notice.update(text=f"{notice['why']} It went on after {time.monotonic() - begun:.0f} seconds.", error=False)
                return message
        except Exception as error:
            problem, failed = error, True
        passing, busy, asked = getattr(problem, "passing", False), getattr(problem, "word", "") == "busy", getattr(problem, "wait", None) or 0
        left = turns if busy else waits
        if getattr(problem, "too_long", False) and shortened < 2:
            shortened += 1
            m.compact(agent, hard=True)
        elif passing and left and asked <= 300:
            wait, why = left.pop(0), str(problem).rstrip(". ") + "."
            if busy:
                wait, why = asked or wait, "Too many requests for the moment."
            notice = notice or m.touch({"kind": "notice", "text": "", "error": not busy}, agent)
            until = time.monotonic() + wait
            while time.monotonic() < until and not agent["stop"]:
                notice.update(why=why, text=f"{why} Trying again in {until - time.monotonic():.0f} seconds.")
                m.touch()
                time.sleep(0.1)
            if agent["stop"]:
                return {"role": "assistant", "content": ""}
            notice["text"] = f"{why} Trying again."
        elif passing or again or failed and agent["messages"][-1]["role"] != "tool":
            raise problem
        else:
            again = True


def loop_step(agent):
    """Returns True while there is more to do. Everything the user has sent by now goes into this request, in order."""
    with m.s["lock"]:
        texts, agent["queue"][:] = list(agent["queue"]), []
    if texts and not agent["child"] and m.piece("guard").until() != "chat":
        agent["allowed"].clear()  # a yes counted until this message
    if texts and any(x.get("own") for x in agent["items"]) and (heard := m.piece("user")._heard(agent)):
        agent["messages"].append({"role": "user", "content": heard})
    for text in texts:
        sent = getattr(text, "sent", text)  # with the values of what stands in {…}
        m.touch({"kind": "user", "text": text, **({"sent": sent} if sent != text else {})}, agent)
        agent["asks"].append(sent)
        agent["messages"].append({"role": "user", "content": sent})
    notes, agent["notes"] = agent["notes"], []
    if notes:
        agent["messages"].append({"role": "user", "content": "[from the harness, not the user] " + "\n".join(notes)})
    if agent["percent"] >= 80:
        m.compact(agent)
    if not agent["child"]:
        m.session(agent)  # what the user said is safe, whatever happens next
    message = reply(agent)
    cut, calls = message.pop("cut", False), message.get("tool_calls", [])
    if message.get("content") or message.get("tool_calls"):
        agent["messages"].append(message)
    for call in calls:
        wanted, why = m.mend(call["function"], cut and call is calls[-1])
        if not agent["child"]:
            m.session(agent)  # before it runs: such code can end the whole program
        try:
            result = "Not run: the user stopped the turn."
            if not agent["stop"]:
                result = m.attempt(agent, call["function"]["name"], wanted, why)
        except Exception as error:  # a tool call without a result would spoil the whole conversation
            result = f"Not run: {type(error).__name__}: {error}"
        result += m.circle(agent, call["function"]["name"], wanted, result)
        agent["messages"].append({"role": "tool", "tool_call_id": call["id"], "content": result})
    m.writing(agent)
    if not agent["child"]:
        m.session(agent)
    m.piece("circle").circles(agent)
    return not agent["stop"] and not m.s["quit"] and bool(calls)
