"""Deploy-time check: can this venv actually build a Tk window?

`import tkinter` is NOT sufficient. Python 3.13 venvs on Windows import tkinter
fine but fail at Tk() with "Can't find a usable init.tcl", so a deploy that only
checks the import happily reports success on a venv whose GUI cannot start.

Runs the same TCL_LIBRARY/TK_LIBRARY repair the GUI uses, then constructs and
destroys a real Tk root. Exit 0 = the GUI will start.

On a headless Linux build box there is no display; that is not a venv defect, so
a "no display" error is reported as a skip (exit 0) rather than a failure.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

BASE = Path(getattr(sys, "base_prefix", sys.prefix))
tcl_root = BASE / "tcl"
if tcl_root.is_dir():
    for var, stem in (("TCL_LIBRARY", "tcl"), ("TK_LIBRARY", "tk")):
        if os.environ.get(var):
            continue
        matches = sorted(d for d in tcl_root.glob(f"{stem}8.*") if d.is_dir())
        if matches:
            os.environ[var] = str(matches[-1])

try:
    import tkinter
except Exception as exc:  # noqa: BLE001
    print(f"FAIL: cannot import tkinter: {exc}", file=sys.stderr)
    raise SystemExit(1)

try:
    root = tkinter.Tk()
    root.withdraw()
    root.destroy()
except tkinter.TclError as exc:
    message = str(exc).lower()
    if "display" in message or "no $display" in message:
        print("SKIP: no display available (headless host); venv itself looks fine")
        raise SystemExit(0)
    print(f"FAIL: Tk() could not be created: {exc}", file=sys.stderr)
    raise SystemExit(1)

print(f"OK: Tk {tkinter.TkVersion} window created and destroyed")
raise SystemExit(0)
