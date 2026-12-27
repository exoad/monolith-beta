"""Settings: config.json in the store."""
import json


def config(new=None):
    """The settings as a dict; with a dict, add or change those and save. Nothing is dropped, and the file from before
    stays beside it as config.json.last."""
    path = m.s["home"] / "config.json"
    data = {"model": "", "models": {}}
    if path.exists():
        try:
            data.update(json.loads(path.read_text()))
        except ValueError as error:
            raise m.piece("model").fail(f"{path} is not valid JSON: {error}") from None
    if not data["model"] and data["models"]:
        data["model"] = next(iter(data["models"]))
    if new:
        if "yes" in new and new["yes"] != data.get("yes") and getattr(m.s["local"], "item", None):
            m.piece("guard").need("change how long your yes counts", "Change how long your yes counts?")
        had, both = data["models"], {k: {**data[k], **v} for k, v in new.items() if isinstance(v, dict) and isinstance(data.get(k), dict)}
        if "models" in new and not ("models" in both and all(isinstance(entry, dict) for entry in new["models"].values())):
            raise m.piece("model").fail('"models" must look like {"NAME": {...}}; they are added to those that are there.')
        data.update({**new, **both})
        known = had if getattr(m.s["local"], "item", None) else data["models"]  # the agent's code cannot switch to one it adds just now
        if had and data["model"] not in known:
            raise m.piece("model").fail(f"Nothing was changed: {data['model']!r} is not one of the user's models ({', '.join(had)}). "
                                        "To test the program, start another one with a MONOLITH_HOME of its own.")
        if path.exists():
            m._write(path.with_name("config.json.last"), path.read_text())
        m._write(path, json.dumps(data, indent=2) + "\n")
    return data
