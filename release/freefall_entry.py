"""Frozen entry point for the freefall CLI that ships inside the Taskey installer.

Built from freefall's own virtualenv (.cache/freefall-venv) so its exactly-pinned
dependencies never mix with Taskey's. Taskey runs this executable; it never imports
freefall.
"""
import sys

from freefall.cli import main

if __name__ == "__main__":
    sys.exit(main())
