"""The start stub, the only file that is not a piece: leave a parent behind, make `m`, run the loader, hand over."""
import _signal
_signal.signal(_signal.SIGINT, _signal.SIG_DFL)  # first of all: until main takes over, ctrl+c ends the start without a word
import os, sys
from pathlib import Path

shipped = Path(__file__).resolve().parent / "pieces"
exec((shipped / "parent.py").read_text(), space := {})
start = space["parent"]()  # only the child comes back, so the parent never loads more than this
home = Path(os.environ.get("MONOLITH_HOME") or Path.home() / ".monolith").resolve()
own = [os.dup(number) for number in (0, 1, 2)]
for path in [home / "pieces/loader.py", shipped / "loader.py"]["--safe" in sys.argv:]:
    try:
        m = type("M", (), {})()
        m.s = {**start, "home": home, "shipped": shipped}
        exec(compile(path.read_text(), str(path), "exec"), space := {"m": m})
        space["loader"](m)
        break
    except (Exception, SystemExit):  # a stored loader that fails must not take the terminal with it
        [os.dup2(copy, number) for number, copy in enumerate(own)]
        if path.parent == shipped:
            raise
sys.exit(m.main())
