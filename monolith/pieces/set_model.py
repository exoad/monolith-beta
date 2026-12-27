"""Switches the model."""


def set_model(name):
    """Use this model from the next step on, and remember it."""
    names, models = m.piece("config"), m.config()["models"]
    if not (key := names.named(models, name)):
        raise m.piece("model").fail(f"There is no model {name!r} in config.json.")
    name = names.shown(models, key)
    m.config({"model": name})
    if m.s["agent"]:
        m.s["agent"]["model"] = name
    m.touch()
