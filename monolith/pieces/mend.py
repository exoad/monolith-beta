"""Reads a call that a model wrote badly: exactly as it was meant, or not at all, with an error that the model can act on."""
import json, re

NEEDS = {"python": ["code"], "make": ["name"]}


def mend(function, cut=False):
    """(arguments, why it may not run) of a call. Its name and JSON are put right in place: some servers refuse a whole
    chat with broken ones in it."""
    sent, why, name = function["arguments"] or "{}", "", function["name"]
    same = [n for n in [*NEEDS, *m.s["tools"]] if n.lower() == name.strip().removeprefix("functions.").lower()]
    if name not in same and len(same) == 1:
        name = function["name"] = same[0]
    needs = NEEDS.get(name, [])
    try:
        wanted = json.loads(sent, strict=False)
        wanted = json.loads(wanted, strict=False) if isinstance(wanted, str) else wanted
    except ValueError as error:
        why = (f"broken JSON: {error.msg} near {error.doc[max(0, error.pos - 40):error.pos + 20]}\n"
               'Nothing ran. Inside a string write \\" for " and \\\\ for \\.')
        wanted = {key: said for key in needs if (said := m.piece("writing").text(sent, key))}  # for the screen
    if cut:
        why = f"cut off at the output limit after {len(sent)} characters. Nothing ran. Send it again in smaller parts."
    elif not isinstance(wanted, dict):
        why = "not a JSON object. Nothing ran."
    elif not why and not all(isinstance(wanted.get(key), str) and wanted[key].strip() for key in needs):
        why = f"{name} needs {' and '.join(needs)} as text. Nothing ran."
    wanted = wanted if isinstance(wanted, dict) else {}
    if why or not sent.startswith("{") or not sent.isprintable():
        function["arguments"] = json.dumps(wanted)
    if needs and (fence := re.fullmatch(r"\s*```\w*\n(.*)\n```\s*", str(wanted.get("code")), re.S)):
        wanted["code"] = fence[1]
    return wanted, why
