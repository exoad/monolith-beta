"""Makes room when the conversation gets too long."""
import json

BEGIN = "[from the harness] The conversation so far was shortened.\n"


def middle(text, limit):
    return text if len(text) <= limit else f"{text[:limit // 2]}\n... shortened ...\n{text[-(limit // 2):]}"


def size(messages):
    return len(json.dumps([x.get("back", {}).get("fields", {}).get("content_blocks") or x for x in messages])) // 4  # these hold the words too


def alive(agent):
    """What still exists although the conversation is shortened."""
    names = [n for n, v in agent["space"].items() if not n.startswith("_") and n not in ("m", "user") and not hasattr(v, "piece")]
    return (f"Still alive: the variables in python ({', '.join(names[-60:]) or 'none'}); your tools "
            f"({', '.join(m.s['tools']) or 'none'}); the whole session in "
            f"{m.s['home'] / 'sessions' / (agent['id'] + '.jsonl')}.")


def shorten(messages, hard):
    """Cut old large outputs and code in the middle."""
    for message in messages[:-4]:
        if message["role"] == "tool":
            message["content"] = middle(message["content"], 600)
        for call in message.get("tool_calls", []):
            try:
                wanted = json.loads(call["function"]["arguments"])
                if len(wanted["code"]) > 2000:
                    wanted["code"] = middle(wanted["code"], 1000)
                    call["function"]["arguments"] = json.dumps(wanted)
                    message.get("back", {}).get("fields", {}).pop("content_blocks", None)  # it would send the long one
            except (ValueError, KeyError, TypeError):
                pass
    for message in messages[-4:] if hard else []:
        if message["role"] == "tool":
            message["content"] = middle(message["content"], 4000)


def compact(agent=None, hard=False):
    """Shorten old outputs first, then summarize; the user's words stay as they are."""
    agent = agent or m.s["agent"]
    if not agent["child"]:
        m.session(agent)
    room, before = m.piece("model").limit(agent), size(agent["messages"])
    most = room if hard else 2 * room  # letters: a quarter or half of the room for one message
    for message in agent["messages"]:
        if message["role"] == "user" and message["content"] in agent["asks"]:
            message["content"] = middle(message["content"], most)
    agent["asks"][:] = [middle(text, most) for text in agent["asks"]]
    shorten(agent["messages"], hard)
    after = size(agent["messages"])
    if after > room * 0.5 or hard and after > before * 0.6:
        summarize(agent, room)
    agent["percent"] = min(79, round(100 * size(agent["messages"]) / room))
    agent["rewritten"] = True
    m.touch({"kind": "notice", "text": "The conversation was shortened to make room.", "error": False}, agent)


def summarize(agent, room):
    """Replace all but the last messages by a summary and the user's own words."""
    messages, asks = agent["messages"], agent["asks"]
    cut = next((i for i in range(max(0, len(messages) - 4), len(messages)) if messages[i]["role"] != "tool"),
               len(messages))
    if messages and messages[0]["content"].startswith(BEGIN):
        cut = max(cut, 1)  # an earlier summary goes into the new one
    if not cut:
        return
    old, tail = messages[:cut], messages[cut:]
    text = middle("\n\n".join(f"{x['role']}: {x['content']}" + "".join(
        "\nran: " + c["function"]["arguments"] for c in x.get("tool_calls", [])) for x in old), int(room * 1.5))
    ask = ("Summarize this work of an agent for the agent itself: what was done, what was found, decisions, files, "
           "what is left to do. Plain text, under 400 words.\n\n" + text)
    try:
        summary = m.model(agent, [{"role": "user", "content": ask}], show=False)["content"]
        if not summary.strip():
            raise ValueError("the reply was empty")
    except Exception as error:
        summary = f"(no summary could be made: {error})\n" + middle(text, 4000)
    if agent["stop"]:
        return
    there = [x["content"] for x in tail if x["role"] == "user"]  # these stay, so they are not said twice
    words = "\n".join(f"<user>{text}</user>" for text in asks[:-1] if text not in there)
    block = (BEGIN + (f"The user's earlier messages, word for word:\n{middle(words, room)}\n\n" if words else "")
             + f"What was done:\n{summary}\n\n{alive(agent)}\n\n"
             + (f"The current request, word for word:\n<user>{asks[-1]}</user>" if asks and asks[-1] not in there else ""))
    agent["messages"][:] = [{"role": "user", "content": block}] + tail
