"""Entry point for the packaged AQAS app (AQAS.exe)."""

import sys

from app.cli import main

if __name__ == "__main__":
    code = main()
    if code:
        # Double-clicked apps close their window at once; leave the message readable.
        input("Press Enter to close this window.")
    sys.exit(code)
