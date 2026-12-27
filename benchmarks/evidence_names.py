"""Compare the original roster scan and current name lookup on synthetic text.

Run from the repository root: python -m benchmarks.evidence_names
"""
import re
import statistics
import timeit

from club.config import NAMES
from club.services.evidence import names_in

TEXT = "출석: 김모비, 김광고, 손모비. 오늘 기술 스터디를 진행했습니다. " * 8
REPEATS = 5
ITERATIONS = 3000


def legacy_names_in(text):
    return {
        name for name in NAMES
        if re.search(r"(?<![가-힣])" + name + r"(?![가-힣])", text)
    }


def median_microseconds(function):
    times = timeit.repeat(lambda: function(TEXT), number=ITERATIONS, repeat=REPEATS)
    return statistics.median(times) / ITERATIONS * 1e6


def main():
    assert legacy_names_in(TEXT) == names_in(TEXT), "Name extraction results differ"
    old = median_microseconds(legacy_names_in)
    new = median_microseconds(names_in)
    print(f"{len(NAMES)} members, {len(TEXT)} characters, {REPEATS} x {ITERATIONS} iterations")
    print(f"Legacy: {old:.2f} µs | Current: {new:.2f} µs | Speedup: {old / new:.2f}x")


if __name__ == "__main__":
    main()
