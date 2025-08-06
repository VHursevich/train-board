"""Plan regular-service rides at a single stop or across timed transfers."""

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from timetable import Trip, zero


@dataclass(frozen=True)
class Run:
    day: date
    trip: Trip
    origin: datetime


@dataclass(frozen=True)
class Ride:
    run: Run
    start: str
    depart: datetime
    end: str
    arrive: datetime


class Window:
    def __init__(self, feed, start, minutes):
        if not 0 <= minutes <= 1440:
            raise ValueError("window must be 0 to 1440 minutes")
        if start.tzinfo is None or start.microsecond:
            raise ValueError("use whole seconds with an explicit UTC offset")
        self.feed = feed
        self.start = start.astimezone(UTC)
        self.until = self.start + timedelta(minutes=minutes)
        self.runs = []
        # Extended stop times can lie on previous service days.
        # Include an extra day on each side for offset changes.
        day = self.start.astimezone(feed.zone).date() - timedelta(days=2)
        last = self.until.astimezone(feed.zone).date() + timedelta(days=1)
        while day <= last:
            origin = zero(day, feed.zone)
            for trip in feed.trips:
                if not feed.calendar.active(trip.service, day):
                    continue
                if origin + timedelta(seconds=trip.calls[0].departure) > self.until:
                    continue
                if origin + timedelta(seconds=trip.calls[-1].arrival) < self.start:
                    continue
                self.runs.append(Run(day, trip, origin))
            day += timedelta(days=1)

    def check(self, stop):
        if stop not in self.feed.stops:
            raise ValueError(f"unknown stop {stop}")

    def departures(self, source):
        self.check(source)
        rows = []
        for run in self.runs:
            terminal = None
            for call in reversed(run.trip.calls):
                if call.stop == source and call.pickup and terminal:
                    departure = run.origin + timedelta(seconds=call.departure)
                    if self.start <= departure <= self.until:
                        rows.append(
                            Ride(
                                run,
                                source,
                                departure,
                                terminal.stop,
                                run.origin + timedelta(seconds=terminal.arrival),
                            )
                        )
                if call.drop and terminal is None:
                    terminal = call
        return sorted(rows, key=lambda r: (r.depart, r.run.trip.code, r.run.day))

    def journey(self, source, target, changes=1, buffer=3):
        self.check(source)
        self.check(target)
        if source == target:
            raise ValueError("choose a different destination")
        if not 0 <= changes <= 5 or not 0 <= buffer <= 1440:
            raise ValueError("allow 0 to 5 changes and a 0 to 1440 minute buffer")
        best = {source: (self.start, ())}
        wait = timedelta(minutes=buffer)
        for _ in range(changes + 1):
            # One scan adds at most one ride. Freeze labels while scanning
            # trips to keep results independent of the order in trips.txt.
            updated = best.copy()
            for run in self.runs:
                aboard = None
                for call in run.trip.calls:
                    arrival = run.origin + timedelta(seconds=call.arrival)
                    if arrival > self.until:
                        break
                    existing = updated.get(call.stop)
                    if (
                        aboard
                        and call.drop
                        and (existing is None or arrival < existing[0])
                    ):
                        start, depart, legs = aboard
                        ride = Ride(run, start, depart, call.stop, arrival)
                        updated[call.stop] = (arrival, (*legs, ride))
                    if aboard or not call.pickup or call.stop not in best:
                        continue
                    ready, legs = best[call.stop]
                    depart = run.origin + timedelta(seconds=call.departure)
                    if ready + (wait if legs else timedelta()) <= depart:
                        aboard = (call.stop, depart, legs)
            if updated == best:
                break
            best = updated
        return best[target][1] if target in best else ()
