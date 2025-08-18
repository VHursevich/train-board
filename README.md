# The 25:10 train

It's Saturday at 00:55. A direct train leaves East Pier at 01:02. The next one leaves at 01:10 and heads for West Bay. To reach Hill Road sooner, wait for the **second** train.

    python3 junction.py examples/coast PIER 2026-07-18T00:55Z
    python3 junction.py examples/coast PIER 2026-07-18T00:55Z --to HILL

| Ride | Service day | Board | Alight |
|---|---|---|---|
| N5 | Friday 17 July | East Pier 01:10 | Mill Junction 01:23 |
| X9 | Saturday 18 July | Mill Junction 01:27 | Hill Road 01:42 |

The direct train arrives at 01:58. The night train in [stop_times.txt](examples/coast/stop_times.txt) leaves at **25:10 on Friday**. The connecting service runs on a special date in [calendar_dates.txt](examples/coast/calendar_dates.txt). The included timetable is fictional.

Try these variations.

- Add `--to HILL --buffer 1` to catch the 01:24 connection and arrive at 01:39.
- Add `--to HILL --buffer 5` or `--to HILL --changes 0` and the direct train wins.
- Move the query to `2026-07-25T00:55Z`. The previous Friday's night train was cancelled by a calendar exception.

## Try a public timetable

The [Bay Area Rapid Transit case study](PUBLIC-FEED.md) checks two platforms after midnight and a change to the airport connector. It shows how to verify the result independently against local CSV rows, including a day when the regular service calendar is overridden. The ZIP is downloaded separately.

## Read another timetable

Use Python 3.11 or later with IANA time zone data. Pass a directory or a trusted ZIP containing the schedule files at its root. The query takes a stop ID and an ISO timestamp with an explicit UTC offset. Results are tab-separated and use the agency's time zone. The service-day column identifies the operating date even when the displayed departure occurs a day later.

    python3 junction.py examples/coast --describe
    python3 junction.py examples/coast --find mill
    python3 junction.py schedule.zip ORIGIN 2026-07-18T08:30:00+02:00 --minutes 120
    python3 junction.py schedule.zip ORIGIN 2026-07-18T08:30:00+02:00 --to DEST --changes 2 --buffer 6

`--minutes` defaults to 90 and ranges from 0 through 1440. Departures include both boundaries, with wait minutes rounded up. For a journey, arrival must also be inside the window. By default one change is allowed and the transfer buffer is three minutes. The command exits 1 if there is no matching service and 2 for invalid input.

## Scope of the planner

This is a fixed-schedule subset of the [GTFS Schedule reference](https://gtfs.org/documentation/schedule/reference/). It reads agency, stops, trips, stop times, calendar and calendar dates. Either calendar table can stand alone. It uses local noon minus twelve elapsed hours for the service-day clock and carries out comparisons in UTC, including on daylight-saving transition days.

Use a station ID to search all its boarding platforms or supply one platform ID to be specific. Entrances are excluded. The departure board shows the final stop where regular alighting is permitted. If the optional feed metadata and the service calendar have disjoint date ranges, the CLI warns on stderr and follows service dates.

The planner keeps the earliest arrivals by platform and incoming route, or by incoming trip when the transfer rules distinguish them. A later arrival can be the first train allowed to connect. Each scan adds one ride and uses only the preceding round's arrivals. Equal arrival times across rounds favour fewer rides.

At a single stop the default minimum connection is the chosen buffer. Changes between distinct platforms require an explicit directed transfer. Station-level rules expand to their child platforms. The most specific matching trip or route rule applies. Types 0 and 1 retain the chosen buffer, type 2 raises it to any larger published minimum, and type 3 prohibits the connection. In-seat transfers are unsupported. The planner uses published times and does not model a train waiting for a delayed connection.

Only regular pickup and drop-off are used. Every call needs explicit arrival and departure times below 48 hours. Agencies must share one time zone. Frequency-based feeds are rejected. The calculation ignores pathways, booking rules, fares, live changes and accessibility. Confirm connections separately before travelling. Input tables are held in memory.

## A quick board from a pipe

For one service day there is a smaller CSV command.

    printf 'trip,departure\nA,23:58:00\nB,25:10:00\n' | python3 board.py 23:55:00 90

It prints waits of 3 and 75 minutes. Use the same service-day origin throughout. Run `python3 -m unittest -v` to check both readers, offset changes, exceptions, ZIP loading and transfer boundaries.
