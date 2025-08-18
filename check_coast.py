"""Cross-check a local Bay Area Rapid Transit ZIP directly against source rows.

This is a deliberately narrow audit. It enumerates a small set of possible
trips directly from CSV in local service seconds, independently of the
production calendar and path scan. It makes no requests and writes no files.
"""

import argparse
import csv
import hashlib
import io
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zipfile import ZipFile

from journeys import Window
from timetable import load


def read(archive, table):
    with archive.open(table + ".txt") as member:
        return list(csv.DictReader(io.TextIOWrapper(member, encoding="utf-8-sig")))


def active(rows, changes, day):
    date_code = day.strftime("%Y%m%d")
    weekday = (
        "monday",
        "tuesday",
        "wednesday",
        "thursday",
        "friday",
        "saturday",
        "sunday",
    )[day.weekday()]
    services = {
        r["service_id"]
        for r in rows
        if r["start_date"] <= date_code <= r["end_date"] and r[weekday] == "1"
    }
    for row in changes:
        if row["date"] != date_code:
            continue
        if row["exception_type"] == "1":
            services.add(row["service_id"])
        else:
            services.discard(row["service_id"])
    return services


def tick(stamp):
    h, m, s = (int(v) for v in stamp.split(":"))
    return h * 3600 + m * 60 + s


def local_seconds(stamp, day, zone):
    local = stamp.astimezone(zone)
    return (
        (local.date() - day).days * 86400
        + local.hour * 3600
        + local.minute * 60
        + local.second
    )


def normal(call, column):
    return call.get(column, "") in {"", "0"}


def audit(path, day):
    feed = load(path)
    midnight = datetime.combine(day, time(), tzinfo=feed.zone)
    if (
        midnight.utcoffset() != (midnight + timedelta(days=1)).utcoffset()
        or midnight.utcoffset() != (midnight - timedelta(days=1)).utcoffset()
    ):
        raise ValueError(
            "use a day away from clock changes for this wall-clock cross-check"
        )
    with ZipFile(path) as archive:
        calendar = read(archive, "calendar")
        changes = read(archive, "calendar_dates")
        stops = read(archive, "stops")
        trips = {r["trip_id"]: r["service_id"] for r in read(archive, "trips")}
        transfers = read(archive, "transfers")
        calls = defaultdict(list)
        for row in read(archive, "stop_times"):
            calls[row["trip_id"]].append(row)
    for stops_on_trip in calls.values():
        stops_on_trip.sort(key=lambda c: int(c["stop_sequence"]))

    def children(station):
        values = {
            r["stop_id"]
            for r in stops
            if r["parent_station"] == station
            and r.get("location_type", "") in {"", "0"}
        }
        if not values:
            raise ValueError(f"{station}: no platforms in this feed")
        return values

    pier = children("EMBR")
    junction = children("COLS")
    airport = children("OAKL")
    today = active(calendar, changes, day)
    yesterday = day - timedelta(days=1)
    previous = active(calendar, changes, yesterday)

    expected = []
    for service_day, services, shift in [
        (yesterday, previous, -86400),
        (day, today, 0),
    ]:
        for trip, rows in calls.items():
            if trips[trip] not in services:
                continue
            for i, call in enumerate(rows):
                if call["stop_id"] not in pier or not normal(call, "pickup_type"):
                    continue
                when = tick(call["departure_time"]) + shift
                if 0 <= when <= 3600 and any(
                    normal(later, "drop_off_type") for later in rows[i + 1 :]
                ):
                    expected.append((service_day, trip, call["stop_id"], when))
    actual = [
        (r.run.day, r.run.trip.code, r.start, local_seconds(r.depart, day, feed.zone))
        for r in Window(feed, midnight, 60).departures("EMBR")
    ]
    if not expected or sorted(expected) != sorted(actual):
        raise ValueError(
            f"midnight check failed or no data for {day} ({len(expected)} in source, {len(actual)} on board)"
        )

    # The airport link uses unqualified directed type-2 transfers. Reject
    # changes to that assumption instead of silently checking a different rule.
    limits = {}
    for rule in transfers:
        a, b = rule["from_stop_id"], rule["to_stop_id"]
        if a not in junction or b not in junction or a == b:
            continue
        if rule["transfer_type"] != "2" or any(
            rule.get(k)
            for k in ("from_trip_id", "to_trip_id", "from_route_id", "to_route_id")
        ):
            raise ValueError(
                "expected station connector rules without route qualifiers"
            )
        limits[a, b] = max(180, int(rule["min_transfer_time"]))

    incoming = []
    outgoing = []
    for trip, rows in calls.items():
        if trips[trip] not in today:
            continue
        for i, start in enumerate(rows):
            platform = start["stop_id"]
            if platform not in pier | junction or not normal(start, "pickup_type"):
                continue
            when = tick(start["departure_time"])
            if not 8 * 3600 <= when <= 9 * 3600 + 1800:
                continue
            for end in rows[i + 1 :]:
                stop = end["stop_id"]
                if not normal(end, "drop_off_type"):
                    continue
                arrival = tick(end["arrival_time"])
                if arrival > 9 * 3600 + 1800:
                    break
                leg = (trip, platform, when, stop, arrival)
                if platform in pier and stop in junction:
                    incoming.append(leg)
                if platform in junction and stop in airport:
                    outgoing.append(leg)
    pairs = []
    for first in incoming:
        for second in outgoing:
            minimum = limits.get((first[3], second[1]))
            if minimum is not None and second[2] - first[4] >= minimum:
                pairs.append((first, second))
    if not pairs:
        raise ValueError("no morning connector in source rows")
    plan = Window(feed, midnight + timedelta(hours=8), 90).journey("EMBR", "OAKL")
    key = tuple(
        (
            ride.run.trip.code,
            ride.start,
            local_seconds(ride.depart, day, feed.zone),
            ride.end,
            local_seconds(ride.arrive, day, feed.zone),
        )
        for ride in plan
    )
    if key not in pairs or key[-1][-1] != min(pair[1][-1] for pair in pairs):
        raise ValueError(
            "selected itinerary differs from the earliest explicit connector pair"
        )
    print("ZIP SHA-256", hashlib.sha256(path.read_bytes()).hexdigest())
    print(
        f"{day} midnight board: {len(actual)} departures, {sum(r[0] == yesterday for r in actual)} from yesterday"
    )
    print(f"Morning check: {len(pairs)} feasible pairs via Coliseum")
    print(
        f"Selected trips {key[0][0]} and {key[1][0]}, change {key[1][2] - key[0][4]} s"
    )
    if feed.warning:
        print("warning:", feed.warning)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("zip", type=Path)
    parser.add_argument("day", type=date.fromisoformat)
    args = parser.parse_args()
    audit(args.zip, args.day)
