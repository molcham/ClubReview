"""Convert an editable weekly Asia/Seoul schedule to a provider's UTC cron."""

import argparse
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
DEFAULT_DAY = "mon"
DEFAULT_TIME = "00:00"


def utc_cron(weekday=DEFAULT_DAY, clock=DEFAULT_TIME):
    hour, minute = map(int, clock.split(":"))
    # Korea has a fixed UTC+9 offset. Include rollover to the previous UTC day.
    local = datetime(2026, 12, 7, hour, minute, tzinfo=ZoneInfo("Asia/Seoul"))
    local += timedelta(days=DAYS.index(weekday))
    utc = local.astimezone(timezone.utc)
    return f"{utc.minute} {utc.hour} * * {(utc.weekday() + 1) % 7}"


def main():
    parser = argparse.ArgumentParser(description="Asia/Seoul → UTC cron")
    parser.add_argument("--weekday", choices=DAYS, default=DEFAULT_DAY)
    parser.add_argument("--time", default=DEFAULT_TIME, help="Asia/Seoul HH:MM")
    args = parser.parse_args()
    try:
        print(utc_cron(args.weekday, args.time))
    except ValueError:
        parser.error("시간은 00:00~23:59 HH:MM 형식으로 지정하세요.")


if __name__ == "__main__":
    main()
