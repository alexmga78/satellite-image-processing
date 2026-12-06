"""One way to end every command-line entry point.

    if __name__ == "__main__":
        run_main(main)

A part that is not built yet raises NotImplementedError naming its owner, and
the command then exits with code 3. `make smoke` reads that code as "skipped".
"""

from __future__ import annotations

import sys
from collections.abc import Callable

EXIT_NOT_IMPLEMENTED = 3


def run_main(main: Callable[[], int | None]) -> None:
    """Call main() and exit with its return code, or with 3 for a stub."""
    try:
        code = main()
    except NotImplementedError as exc:
        print(f"not implemented yet: {exc}", file=sys.stderr)
        raise SystemExit(EXIT_NOT_IMPLEMENTED) from None
    raise SystemExit(code or 0)
