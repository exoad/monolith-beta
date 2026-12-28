"""Anthropic's Messages format, for a model with "format": "anthropic". A chat is kept in one form, that of chat completions; this piece only
translates at the edge: the request on its way out, the stream on its way in. A further format would be a piece like this one."""
import json

VERSION, BETA = "2026-10-21", "thinking-binding-controls-2026-08-01"
CACHE = {"cache_control": {"type": "ephemeral"}}  # up to here the next request finds everything in the cache, and pays a small part
# Thinking is bound to all that stood before it. Mono changes its own prompt and tools in the middle of a chat: what does not fit any more is dropped by the server.
THINKING = {"type": "adaptive", "display": "summarized", "block_binding": {"prefix_mismatch_behavior": "drop_block"}}


def headers(given):
    """The same key, as this format wants it."""
    out = {name: value for name, value in given.items() if name != "Authorization"}
    return {**out, "anthropic-version": VERSION, **({"x-api-key": given["Authorization"].removeprefix("Bearer ")} if "Authorization" in given else {})}


def blocks(message, ids):
    """The content of one message of the chat as blocks; ids gets the new names of its calls, since those of other providers may not be allowed or unique."""
    if message["role"] == "tool":
        return [{"type": "tool_result", "tool_use_id": ids.get(message["tool_call_id"], message["tool_call_id"]), "content": message["content"]}]
    if message.get("content_blocks"):  # this model's own answer goes back as it came
        return message["content_blocks"]
    out = [{"type": "text", "text": message["content"]}] if (message.get("content") or "").strip() else []
    for call in message.get("tool_calls") or []:
        ids[""] = ids.get("", 0) + 1
        ids[call["id"]] = f"call_{ids['']}"
        try:
            given = json.loads(call["function"]["arguments"])
        except ValueError:
            given = None
        out.append({"type": "tool_use", "id": ids[call["id"]], "name": call["function"]["name"], "input": given if isinstance(given, dict) else {}})
    return out


def anthropic(entry, given, body):
    """(address, headers, body) of the request, from those for chat completions."""
    rows, ids, system = [], {}, []
    for message in body["messages"]:
        if message["role"] == "system":
            system.append({"type": "text", "text": message["content"], **CACHE})
            continue
        role, content = "assistant" if message["role"] == "assistant" else "user", blocks(message, ids)
        if rows and rows[-1]["role"] == role:  # all results of one answer stand in one message, and what the user said after them
            rows[-1]["content"] += content
        elif content:
            rows.append({"role": role, "content": list(content)})
    if rows and rows[-1]["role"] == "user":
        rows[-1]["content"][-1] = {**rows[-1]["content"][-1], **CACHE}
    left = {key: value for key, value in body.items() if key not in ("messages", "tools", "stream_options", "reasoning_effort", "temperature", "top_p", "top_k")}
    out, given = {"max_tokens": 64000, "thinking": THINKING, **left, "messages": rows, **({"system": system} if system else {})}, headers(given)
    own = out["thinking"].get("type") == "adaptive"  # else a model or a server that knows only the older half
    if "block_binding" in out["thinking"]:
        given["anthropic-beta"] = BETA
    if body.get("tools"):
        out["tools"] = [{"name": one["name"], "description": one["description"], "input_schema": one["parameters"], **({"eager_input_streaming": True} if own else {})}
                        for one in (tool["function"] for tool in body["tools"])]  # eager: code is seen while it is written
    return entry["base_url"].rstrip("/") + "/messages", given, out


class Reader:
    """Takes the events of a stream and gives chunks as chat completions sends them. The whole answer stands in the last one, to go back unchanged."""

    def __init__(self):
        self.blocks, self.usage, self.whole = [], {}, True

    def __call__(self, event):
        kind, delta = event.get("type"), event.get("delta") or {}
        chunk = lambda delta, **more: [{"choices": [{"delta": delta, **more}]}]
        if kind == "error":
            error = event.get("error") or {}
            passing = error.get("type") in ("overloaded_error", "api_error", "rate_limit_error", "timeout_error")
            raise m.piece("model").fail(f"The model server reported: {error.get('message')}", passing=passing, broken=passing)
        if kind == "message_start":
            self.usage.update(event["message"].get("usage") or {})
        elif kind == "content_block_start":
            block = dict(event["content_block"])
            self.blocks.append(block)
            if block["type"] == "tool_use":
                block["input"] = ""
                return chunk({"tool_calls": [{"index": event["index"], "id": block["id"], "function": {"name": block["name"], "arguments": ""}}]})
            if block.get("text"):
                return chunk({"content": block["text"]})
        elif kind == "content_block_delta":
            block = self.blocks[-1]
            for name, field in (("text", "text"), ("thinking", "thinking"), ("signature", "signature"), ("partial_json", "input")):
                if isinstance(delta.get(name), str):
                    block[field] = (block.get(field) or "") + delta[name]
            if delta.get("partial_json"):
                return chunk({"tool_calls": [{"index": event["index"], "function": {"arguments": delta["partial_json"]}}]})
            shown = {"content": delta.get("text"), "reasoning_content": delta.get("thinking")}
            return chunk(shown) if any(shown.values()) else []
        elif kind == "content_block_stop" and self.blocks[-1]["type"] == "tool_use":
            try:
                self.blocks[-1]["input"] = json.loads(self.blocks[-1]["input"] or "{}")
            except ValueError:
                self.whole = False  # the call broke off
        elif kind == "message_delta":
            self.usage.update({key: value for key, value in (event.get("usage") or {}).items() if value is not None})
            why = delta.get("stop_reason")
            if why == "refusal":
                about = delta.get("stop_details") or {}
                raise m.piece("model").fail(" ".join(filter(None, [f"The model declined this{' (' + about['category'] + ')' if about.get('category') else ''}.", about.get("explanation")])))
            total = sum(self.usage.get(name) or 0 for name in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens"))
            whole = [block for block in self.blocks if block["type"] != "text" or block["text"].strip()] if self.whole and why else []
            finish = "length" if why in ("max_tokens", "model_context_window_exceeded") else "tool_calls" if why == "tool_use" else "stop"
            return [{**chunk({"content_blocks": whole}, finish_reason=finish if why else None)[0], "usage": {"total_tokens": total}}]
        return []
