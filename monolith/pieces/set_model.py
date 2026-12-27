"""Switches the model."""


def set_model(name):
    """Use this model from the next step on, and remember it."""
    if name not in m.config()["models"]:
        raise m.piece("model").fail(f"There is no model {name!r} in config.json.")
    m.config({"model": name})
    if m.s["agent"]:
        m.s["agent"]["model"] = name
    m.touch()
