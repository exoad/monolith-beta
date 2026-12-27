"""The colors: three greys for plain words and one color for each job. tests/test_visible.py checks that they can be told
apart, also by people with a color weakness. Change one here and the whole screen follows."""

SCALE = {
    # grounds: the page, what was opened, your message and the chosen row; and the changed lines of a file
    "base": "0c0c0f", "opened": "2b2b2c", "band": "404041", "add_bg": "2a3212", "remove_bg": "451f1b",
    # plain words: text, what is beside it, a hint
    "text": "f2f2f4", "soft": "b1b1b3", "hint": "878789",
    # one color for each job
    "error": "f59190",    # it failed, it was removed
    "keyword": "f59190",  # words of the language
    "string": "afb30c",   # text in quotes, and what worked
    "add": "afb30c",      # what was added
    "warn": "fecf4a",     # running, waiting, a warning
    "shine": "fff3d0",    # the light that moves over the word running
    "number": "e297aa",   # numbers, counts and sizes
    "builtin": "ff9c4a",  # what is built in, the programs of the shell
    "tool": "9ed39c",     # the name of a tool or a function
    "input": "93bcae",    # parameters, paths, names of files, code in a sentence
    "side": "b9a994",     # remarks: comments, thoughts, time
    # lines, and the light that runs along the text box
    "border": "7c7c7e", "glow4": "909092", "glow3": "a8a8aa", "glow2": "cccccd", "glow1": "f4f4f5",
}


# the 256 colors have no nearest one that stays readable or apart for these, so their number was picked by hand
TUNED = {"f59190": 217, "afb30c": 184, "fecf4a": 228, "e297aa": 218, "93bcae": 152, "b9a994": 187}

# the colors 16 to 255: the cube, then the greys
STEPS = (0, 95, 135, 175, 215, 255)
FIXED = [(r, g, b) for r in STEPS for g in STEPS for b in STEPS] + [(8 + 10 * i,) * 3 for i in range(24)]


def color(value):
    """Hex rrggbb -> ((red, green, blue), index in the 256 colors). A number written after the hex, as in older themes, is not read."""
    code = value.split()[0].lower()
    rgb = tuple(bytes.fromhex(code))
    near = min(range(240), key=lambda i: sum(w * (a - b) ** 2 for w, a, b in zip((3, 6, 1), rgb, FIXED[i])))
    return rgb, TUNED.get(code, 16 + near)


TABLE = {name: color(value) for name, value in SCALE.items()}


def theme():
    """name -> ((red, green, blue), index in the 256 colors)."""
    return TABLE
