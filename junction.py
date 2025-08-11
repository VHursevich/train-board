"""Look up scheduled departures and earliest arrivals from a local timetable."""

import argparse
import csv
import sys
from datetime import datetime
from zipfile import BadZipFile

from journeys import Window
from timetable import load


def report(args):
    feed = load(args.source)
    if feed.warning:
        print("warning:", feed.warning, file=sys.stderr)
    if args.describe:
        first, last = feed.span
        return [
            f"agency timezone\t{feed.zone}",
            f"calendar range\t{first} to {last}",
            f"trips\t{len(feed.trips)}",
            f"stop calls\t{sum(len(t.calls) for t in feed.trips)}",
        ]
    if args.find:
        query = args.find.casefold()
        matches = [
            f"{sid}\t{name}\t{','.join(feed.network.at(sid))}"
            for sid, name in sorted(feed.stops.items())
            if sid in feed.network.platforms
            and (query in sid.casefold() or query in name.casefold())
        ]
        return ["stop_id\tname\tplatforms", *matches] if matches else []
    win = Window(feed, datetime.fromisoformat(args.start), args.minutes)

    def clock(dt):
        return dt.astimezone(feed.zone).isoformat(timespec="seconds")

    rows = []
    if args.to is not None:
        rides = win.journey(args.stop, args.to, args.changes, args.buffer)
        if not rides:
            return []
        rows.append("service_day\ttrip\tfrom\tdepart\tto\tarrive")
        for r in rides:
            rows.append(
                f"{r.run.day}\t{r.run.trip.code}\t{r.start}\t{clock(r.depart)}\t{r.end}\t{clock(r.arrive)}"
            )
    else:
        rides = win.departures(args.stop)
        if not rides:
            return []
        rows.append("wait_min\tdepart\tservice_day\troute\tplatform\ttrip\ttowards")
        for r in rides:
            wait = (int((r.depart - win.start).total_seconds()) + 59) // 60
            rows.append(
                f"{wait}\t{clock(r.depart)}\t{r.run.day}\t{r.run.trip.route}\t{r.start}\t{r.run.trip.code}\t{feed.stops[r.end]}"
            )
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", help="directory or ZIP")
    parser.add_argument("stop", nargs="?", help="origin stop_id")
    parser.add_argument(
        "start", nargs="?", help="ISO local date and time with UTC offset"
    )
    parser.add_argument(
        "--minutes", default=90, type=int, help="inclusive horizon in minutes"
    )
    parser.add_argument("--to", help="destination stop_id for an itinerary")
    parser.add_argument("--changes", type=int, help="maximum transfers, default 1")
    parser.add_argument(
        "--buffer", type=int, help="minimum transfer minutes, default 3"
    )
    info = parser.add_mutually_exclusive_group()
    info.add_argument(
        "--describe", action="store_true", help="show calendar range and row counts"
    )
    info.add_argument("--find", help="find stops by partial name or ID")
    args = parser.parse_args()
    if args.find or args.describe:
        if args.stop or args.start or args.to:
            parser.error("run feed inspection separately from the query")
    elif not args.stop or not args.start:
        parser.error("specify stop and start or use --find or --describe")
    if args.to is None and (args.changes is not None or args.buffer is not None):
        parser.error("--changes and --buffer require --to")
    if args.changes is None:
        args.changes = 1
    if args.buffer is None:
        args.buffer = 3
    try:
        rows = report(args)
    except (
        ValueError,
        OSError,
        csv.Error,
        OverflowError,
        BadZipFile,
        RuntimeError,
    ) as exc:
        parser.error(str(exc))
    if not rows:
        parser.exit(1, "No matching service in this window.\n")
    print("\n".join(rows))


if __name__ == "__main__":
    main()
