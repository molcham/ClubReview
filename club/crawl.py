"""Compatibility entry point for python -m club.crawl."""

from club.crawler.runner import main

if __name__ == "__main__":
    raise SystemExit(main())
