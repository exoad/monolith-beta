"""What the model can call: make, python, and every tool the agent made."""
import inspect

KINDS = {"str": "string", "int": "integer", "float": "number", "bool": "boolean", "list": "array", "dict": "object"}


def schema(name, text, properties, required):
    return {"type": "function", "function": {"name": name, "description": text, "parameters": {
        "type": "object", "properties": properties, "required": required}}}


def kind(parameter):
    """The JSON type of a parameter, from its annotation or its default."""
    hint = parameter.annotation
    return KINDS.get(getattr(hint, "__name__", hint) if hint is not parameter.empty else "") or (
        KINDS.get(type(parameter.default).__name__) if parameter.default is not parameter.empty else None)


def made(name, facts=""):
    """One of the agent's own tools as a schema, with what is known about it from earlier chats."""
    fn, properties, required = m._function(name), {}, []
    for key, parameter in inspect.signature(fn).parameters.items():
        if parameter.kind in (parameter.VAR_POSITIONAL, parameter.VAR_KEYWORD):
            continue
        properties[key] = {"type": kind(parameter)} if kind(parameter) else {}
        if parameter.default is parameter.empty:
            required.append(key)
        else:
            properties[key]["description"] = f"default {parameter.default!r}"
    if "note" not in properties:
        properties["note"] = {"type": "string", "description": "a few words for the user: what this try is"}
    return schema(name, "\n".join(filter(None, [(fn.__doc__ or name).strip(), facts])), properties, required)


def offer(agent):
    """The list of tools sent with every request."""
    text = {"type": "string"}
    return [
        schema("make", "Keep the function `name` that ran in python (its def, with all it needs) as a tool of yours, or as a better version of one. "
               "It can be called directly from then on, now and in later chats.",
               {"name": text, "note": {"type": "string", "description": "a few words for the user: what is new in this version"}},
               ["name", "note"]),
        schema("python", "Run Python, in a persistent namespace; shows what is printed and the last "
               "expression. sh(command), read, write, replace, http and your tools are there by name.",
               {"code": text, "note": {"type": "string", "description": "a few words for the user: what this is for"}},
               ["code", "note"]),
        *[made(name, agent["facts"].get(name)) for name in m.s["tools"]]]
