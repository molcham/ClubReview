"""Compatibility entry point for python -m club.sheets."""

from club.integrations.sheets import main

if __name__ == "__main__":
    raise SystemExit(main())
