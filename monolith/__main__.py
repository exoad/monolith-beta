"""The start stub, the only file that is not a piece: make `m`, run the loader, hand over."""
import _signal
_signal.signal(_signal.SIGINT, _signal.SIG_DFL)  # first of all: until main takes over, ctrl+c ends the start without a word
_signal.signal(_signal.SIGQUIT, _signal.SIG_DFL)  # mono.sh starts this with both of them switched off
import os, sys
from importlib.machinery import SourceFileLoader
from pathlib import Path

shipped = Path(__file__).resolve().parent / "pieces"
home = Path(os.environ.get("MONOLITH_HOME") or Path.home() / ".monolith").resolve()
own = [os.dup(number) for number in (0, 1, 2)]
for path in [home / "pieces/loader.py", shipped / "loader.py"]["--safe" in sys.argv:]:
    try:
        m = type("M", (), {})()
        m.s = {"home": home, "shipped": shipped}
        if path.parent == shipped:  # Python keeps the compiled code of these; compiling it here would cost 3 MB
            code = SourceFileLoader("loader", str(path)).get_code("loader")
        else:
            code = compile(path.read_text(), str(path), "exec")
        exec(code, space := {"m": m})
        space["loader"](m)
        break
    except (Exception, SystemExit):  # a stored loader that fails must not take the terminal with it
        [os.dup2(copy, number) for number, copy in enumerate(own)]
        if path.parent == shipped:
            raise
sys.exit(m.main())
