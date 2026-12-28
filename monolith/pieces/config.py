"""Settings: config.json in the store."""
import json
import re

PORTS = {"11434": "ollama", "1234": "lmstudio", "8080": "llama.cpp", "8000": "vllm"}  # on this computer


def called(entry):
    """<provider>/<model> for an entry of "models", or "" when the entry does not tell. The setup uses it too."""
    entry = entry if isinstance(entry, dict) else {}
    model, at = str(entry.get("model") or ""), re.match(r"\w+://(?:\[(.+?)\]|([^/:]+))(?::(\d+))?", str(entry.get("base_url") or ""))
    if not at or not model:
        return ""
    host = (at[1] or at[2]).lower()
    if host in ("localhost", "127.0.0.1", "::1"):
        host = PORTS.get(at[3], "local")
    elif not re.fullmatch(r"[\d.]+|.*:.*", host):  # an IP address stays
        host = "xai" if host == "api.x.ai" else host.removeprefix("api.").split(".")[0]
    if re.search(r"^([/~.]|\w:\\)|\.gguf$", model, re.I):  # a file
        model = re.sub(r"\.gguf$", "", re.split(r"[/\\]", model.rstrip("/\\"))[-1], flags=re.I)
    return model if model.startswith(host + "/") else f"{host}/{model}"  # not openrouter/openrouter/auto


def named(models, name):
    """The key in "models" that a name means: the key itself or <provider>/<model>; None if there is none."""
    return name if name in models else next((key for key, entry in models.items() if called(entry) == name), None)


def shown(models, key):
    """How this one is shown: <provider>/<model>, unless that is another one. A name that has this form already was chosen."""
    new = "" if "/" in key else called(models[key])
    return new if new and named(models, new) == key else key


def config(new=None):
    """The settings as a dict; with a dict, add or change those and save. Nothing is dropped, and the file from before
    stays beside it as config.json.last."""
    path = m.s["home"] / "config.json"
    data = {"model": "", "models": {}}
    if path.exists():
        try:
            data.update(json.loads(path.read_text("utf-8-sig")))  # Notepad puts a mark in front
        except ValueError as error:
            raise m.piece("model").fail(f"{path} is not valid JSON: {error}") from None
    if not data["model"] and data["models"]:
        data["model"] = next(iter(data["models"]))
    written = data["model"]
    if isinstance(data["models"], dict) and (key := named(data["models"], written)):
        data["model"] = shown(data["models"], key)
    if new:
        if "yes" in new and new["yes"] != data.get("yes") and getattr(m.s["local"], "item", None):
            m.piece("guard").need("change how long your yes counts", "Change how long your yes counts?")
        had, both = data["models"], {k: {**data[k], **v} for k, v in new.items() if isinstance(v, dict) and isinstance(data.get(k), dict)}
        if "models" in new and not ("models" in both and all(isinstance(entry, dict) for entry in new["models"].values())):
            raise m.piece("model").fail('"models" must look like {"NAME": {...}}; they are added to those that are there.')
        data.update({**new, **both})
        known = had if getattr(m.s["local"], "item", None) else data["models"]  # the agent's code cannot switch to one it adds just now
        if had and not named(known, data["model"]):
            raise m.piece("model").fail(f"Nothing was changed: {data['model']!r} is not one of the user's models ({', '.join(shown(had, key) for key in had)}). "
                                        "To test the program, start another one with a MONOLITH_HOME of its own.")
        if path.exists():
            m._write(path.with_name("config.json.last"), path.read_text())
        m._write(path, json.dumps({**data, "model": data["model"] if "model" in new else written}, indent=2) + "\n")
    return data
