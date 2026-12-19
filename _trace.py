"""Standalone traceback viewer launched in the user's terminal."""

import sys
from pathlib import Path


if __name__ == "__main__":
    trace = Path(sys.argv[1])
    if trace.name != "trace.txt" or not trace.parent.name.startswith("pyencase-"):
        raise SystemExit("Invalid pyencase trace path")
    text = trace.read_text(encoding="utf-8")
    trace.unlink()
    (trace.parent / "trace.command").unlink(missing_ok=True)
    trace.parent.rmdir()
    print("".join(c for c in text if c.isprintable() or c in "\n\t"))
    input("\nEnter — закрыть / Close")
