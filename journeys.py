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

    def departures(self, source):
        platforms = self.feed.network.at(source)
        rows = []
        for run in self.runs:
            terminal = None
            for call in reversed(run.trip.calls):
                if call.stop in platforms and call.pickup and terminal:
                    departure = run.origin + timedelta(seconds=call.departure)
                    if self.start <= departure <= self.until:
                        rows.append(
                            Ride(
                                run,
                                call.stop,
                                departure,
                                terminal.stop,
                                run.origin + timedelta(seconds=terminal.arrival),
                            )
                        )
                if call.drop and terminal is None:
                    terminal = call
        return sorted(rows, key=lambda r: (r.depart, r.run.trip.code, r.run.day))

    def journey(self, source, target, changes=1, buffer=3):
        network = self.feed.network
        starts = set(network.at(source))
        ends = set(network.at(target))
        if starts & ends:
            raise ValueError("choose a different destination")
        if not 0 <= changes <= 5 or not 0 <= buffer <= 1440:
            raise ValueError("allow 0 to 5 changes and a 0 to 1440 minute buffer")

        frontier = {}
        winner = ()
        for round_number in range(changes + 1):
            # Each round adds exactly one ride. Preserve arrival labels
            # by incoming route (or trip) because transfer permissions vary.
            updated = {}
            for run in self.runs:
                aboard = None
                key = run.trip.code if network.by_trip else run.trip.route
                for call in run.trip.calls:
                    arrival = run.origin + timedelta(seconds=call.arrival)
                    if arrival > self.until:
                        break
                    if aboard and call.drop:
                        options = updated.setdefault(call.stop, {})
                        prior = options.get(key)
                        if not prior or arrival < prior[-1].arrive:
                            start, depart, legs = aboard
                            ride = Ride(run, start, depart, call.stop, arrival)
                            path = (*legs, ride)
                            options[key] = path
                            if call.stop in ends and (
                                not winner or arrival < winner[-1].arrive
                            ):
                                winner = path
                    if aboard or not call.pickup:
                        continue
                    depart = run.origin + timedelta(seconds=call.departure)
                    if depart < self.start or depart > self.until:
                        continue
                    if round_number == 0:
                        if call.stop in starts:
                            aboard = (call.stop, depart, ())
                        continue
                    for src in network.origins(call.stop):
                        for path in frontier.get(src, {}).values():
                            last = path[-1]
                            required = network.seconds(
                                src, call.stop, last.run.trip, run.trip, buffer * 60
                            )
                            if (
                                required is not None
                                and last.arrive + timedelta(seconds=required) <= depart
                            ):
                                aboard = (call.stop, depart, path)
                                break
                        if aboard:
                            break
            if not updated:
                break
            frontier = updated
        return winner
