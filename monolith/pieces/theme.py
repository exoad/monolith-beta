"""The colors: three greys for plain words and one color for each job. tests/test_visible.py checks that they can be told
apart, also by people with a color weakness. Change one here and the whole screen follows."""

SCALE = {
    # grounds: the page, what was opened, your message and the chosen row; and the changed lines of a file
    "base": "0c0c0f 232", "opened": "2a2a2b 236", "band": "3f3f40 238", "add_bg": "2a3212 236", "remove_bg": "451f1b 236",
    # plain words: text, what is beside it, a hint
    "text": "f2f2f4 255", "soft": "b0b0b2 249", "hint": "878789 244",
    # one color for each job
    "error": "f59190 217",    # it failed, it was removed
    "keyword": "f59190 217",  # words of the language
    "string": "afb30c 184",   # text in quotes, and what worked
    "add": "afb30c 184",      # what was added
    "warn": "fecf4a 228",     # running, waiting, a warning
    "shine": "fff3d0 231",    # the light that moves over the word running
    "number": "e297aa 218",   # numbers, counts and sizes
    "builtin": "ff9a4a 215",  # what is built in, the programs of the shell
    "tool": "9ed397 151",     # the name of a tool or a function
    "input": "93bcae 152",    # parameters, paths, names of files, code in a sentence
    "side": "b9a994 187",     # remarks: comments, thoughts, time and memory
    # lines, and the light that runs along the text box
    "border": "7c7c7e 244", "glow4": "909092 246", "glow3": "a8a8aa 247", "glow2": "cccccd 251", "glow1": "f4f4f5 231",
}


def theme():
    """name -> ((red, green, blue), index in the 256 colors)."""
    out = {}
    for name, value in SCALE.items():
        rgb, index = value.split()
        out[name] = (tuple(bytes.fromhex(rgb)), int(index))
    return out
