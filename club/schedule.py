"""Compatibility entry point for python -m club.schedule."""

from club.operations.schedule import main

if __name__ == "__main__":
    raise SystemExit(main())
