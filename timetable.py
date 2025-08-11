"""Read a fixed timetable from a small GTFS Schedule directory or ZIP."""

import csv
import io
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from zipfile import ZipFile
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from board import seconds
from interchange import Interchange

DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


def read_tables(source):
    source = Path(source)
    tables = {}
    required = {
        "agency": "agency_timezone",
        "stops": "stop_id stop_name",
        "trips": "trip_id route_id service_id",
        "stop_times": "trip_id stop_sequence stop_id arrival_time departure_time",
        "calendar": "service_id start_date end_date " + " ".join(DAYS),
        "calendar_dates": "service_id date exception_type",
        "transfers": "from_stop_id to_stop_id",
        "feed_info": "",
    }
    archive = None if source.is_dir() else ZipFile(source)
    try:
        names = archive.namelist() if archive else [p.name for p in source.iterdir()]
        if "frequencies.txt" in names:
            raise ValueError("frequency-based service is unsupported")
        for table, columns in required.items():
            filename = table + ".txt"
            if filename not in names and table in {
                "calendar",
                "calendar_dates",
                "transfers",
                "feed_info",
            }:
                tables[table] = []
                continue
            if names.count(filename) != 1:
                raise ValueError(f"expected exactly one {filename}")
            raw = (
                archive.read(filename) if archive else (source / filename).read_bytes()
            )
            rows = csv.DictReader(
                io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True
            )
            fields = rows.fieldnames or []
            if len(fields) != len(set(fields)) or not set(columns.split()).issubset(
                fields
            ):
                raise ValueError(f"{filename}: duplicate or missing columns")
            result = []
            for row in rows:
                if (
                    None in row
                    or None in row.values()
                    or any(not row[key].strip() for key in columns.split())
                ):
                    raise ValueError(f"{filename}: incomplete row {rows.line_num}")
                if any(
                    any(c in value for c in "\x00\r\n\t\x1b") for value in row.values()
                ):
                    raise ValueError(
                        f"{filename}: control character on row {rows.line_num}"
                    )
                result.append({k: v.strip() for k, v in row.items()})
            tables[table] = result
    finally:
        if archive:
            archive.close()
    return tables


def keyed(rows, name):
    by_id = {r[name]: r for r in rows}
    if not by_id or len(by_id) != len(rows):
        raise ValueError(f"empty table or duplicate {name}")
    return by_id


def as_date(text):
    if len(text) != 8 or not text.isdecimal():
        raise ValueError(f"expected YYYYMMDD, got {text!r}")
    return date.fromisoformat(text)


@dataclass(frozen=True)
class Calendar:
    weeks: dict
    exceptions: dict

    @classmethod
    def read(cls, calendar, overrides):
        weeks = {}
        exceptions = {}
        for row in calendar:
            code = row["service_id"]
            start = as_date(row["start_date"])
            end = as_date(row["end_date"])
            if (
                code in weeks
                or end < start
                or any(row[d] not in {"0", "1"} for d in DAYS)
            ):
                raise ValueError(f"invalid or repeated calendar for {code}")
            weeks[code] = (start, end, tuple(row[d] == "1" for d in DAYS))
        for row in overrides:
            key = row["service_id"], as_date(row["date"])
            if key in exceptions or row["exception_type"] not in {"1", "2"}:
                raise ValueError(f"invalid or duplicate calendar exception {key}")
            exceptions[key] = row["exception_type"] == "1"
        return cls(weeks, exceptions)

    def active(self, service, day):
        if (service, day) in self.exceptions:
            return self.exceptions[service, day]
        if service not in self.weeks:
            return False
        start, end, week = self.weeks[service]
        return start <= day <= end and week[day.weekday()]


@dataclass(frozen=True)
class Call:
    position: int
    stop: str
    arrival: int
    departure: int
    pickup: bool
    drop: bool

    @classmethod
    def read(cls, row):
        def regular(column):
            value = row.get(column, "")
            if value not in {"", "0", "1", "2", "3"}:
                raise ValueError(f"invalid {column}")
            return value in {"", "0"}

        arrival = seconds(row["arrival_time"])
        departure = seconds(row["departure_time"])
        if arrival > departure or departure >= 48 * 3600:
            raise ValueError(f"invalid call times on {row['trip_id']}")
        if not row["stop_sequence"].isascii() or not row["stop_sequence"].isdigit():
            raise ValueError("invalid stop sequence")
        return cls(
            int(row["stop_sequence"]),
            row["stop_id"],
            arrival,
            departure,
            regular("pickup_type"),
            regular("drop_off_type"),
        )


@dataclass(frozen=True)
class Trip:
    code: str
    route: str
    service: str
    calls: tuple[Call, ...]


@dataclass(frozen=True)
class Feed:
    zone: ZoneInfo
    stops: dict[str, str]
    calendar: Calendar
    trips: list[Trip]
    network: Interchange
    advertised: tuple[date, date] | None

    @property
    def span(self):
        edges = [
            day
            for start, end, _ in self.calendar.weeks.values()
            for day in (start, end)
        ]
        edges.extend(
            day for (_, day), active in self.calendar.exceptions.items() if active
        )
        if not edges:
            raise ValueError("no dated service in this timetable")
        return min(edges), max(edges)

    @property
    def warning(self):
        if self.advertised is None:
            return None
        start, end = self.advertised
        first, last = self.span
        if last < start or first > end:
            return f"feed_info {start}..{end} does not overlap calendar {first}..{last}. Using service dates."
        return None


def load(source):
    data = read_tables(source)
    zones = {row["agency_timezone"] for row in data["agency"]}
    if len(zones) != 1:
        raise ValueError("one agency time zone required")
    try:
        zone = ZoneInfo(zones.pop())
    except ZoneInfoNotFoundError as e:
        raise ValueError("unknown agency time zone") from e
    calendar = Calendar.read(data["calendar"], data["calendar_dates"])
    known = set(calendar.weeks) | {key[0] for key in calendar.exceptions}
    stop_rows = keyed(data["stops"], "stop_id")
    stops = {sid: s["stop_name"] for sid, s in stop_rows.items()}
    network = Interchange.read(stop_rows, data["transfers"])
    advertised = None
    if data["feed_info"]:
        info = data["feed_info"][0]
        if info.get("feed_start_date") and info.get("feed_end_date"):
            advertised = (
                as_date(info["feed_start_date"]),
                as_date(info["feed_end_date"]),
            )
    trips = keyed(data["trips"], "trip_id")
    calls = {trip: [] for trip in trips}
    for row in data["stop_times"]:
        if row["trip_id"] not in trips or row["stop_id"] not in stops:
            raise ValueError("unknown trip or stop in stop_times")
        calls[row["trip_id"]].append(Call.read(row))
    result = []
    for code, trip in sorted(trips.items()):
        stops_on_trip = sorted(calls[code], key=lambda c: c.position)
        if trip["service_id"] not in known or len(stops_on_trip) < 2:
            raise ValueError(f"{code}: unknown service or fewer than two stops")
        for i, current in enumerate(stops_on_trip[1:], 1):
            previous = stops_on_trip[i - 1]
            if (
                previous.position == current.position
                or previous.departure > current.arrival
            ):
                raise ValueError(f"{code}: repeated position or backwards time")
        result.append(
            Trip(code, trip["route_id"], trip["service_id"], tuple(stops_on_trip))
        )
    return Feed(zone, stops, calendar, result, network, advertised)


def zero(day, zone):
    # Anchor in local time but subtract elapsed hours on the UTC timeline.
    noon = datetime.combine(day, time(12), tzinfo=zone)
    return noon.astimezone(UTC) - timedelta(hours=12)
