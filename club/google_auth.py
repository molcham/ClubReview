"""Compatibility entry point for python -m club.google_auth."""

from club.integrations.google_auth import main

if __name__ == "__main__":
    raise SystemExit(main())
