"""Settings: config.json in the store."""
import json


def config(new=None):
    """The settings as a dict; with a dict, change those keys and save."""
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
        data.update(new)
        m._write(path, json.dumps(data, indent=2) + "\n")
    return data
