"""Station-level queries and explicit, directed GTFS transfer rules."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Rule:
    from_route: str
    to_route: str
    from_trip: str
    to_trip: str
    minimum: int | None

    @property
    def specificity(self):
        # Both trips outrank a trip plus the opposite route. A single
        # trip outranks a pair of route IDs, and so on.
        if self.from_trip and self.to_trip:
            return 5
        if self.from_trip and self.to_route or self.to_trip and self.from_route:
            return 4
        if self.from_trip or self.to_trip:
            return 3
        if self.from_route and self.to_route:
            return 2
        if self.from_route or self.to_route:
            return 1
        return 0

    def applies(self, incoming, outgoing):
        return (
            (not self.from_route or self.from_route == incoming.route)
            and (not self.to_route or self.to_route == outgoing.route)
            and (not self.from_trip or self.from_trip == incoming.code)
            and (not self.to_trip or self.to_trip == outgoing.code)
        )

    @classmethod
    def read(cls, row):
        kind = row.get("transfer_type", "") or "0"
        if kind not in {"0", "1", "2", "3"}:
            raise ValueError(f"unsupported transfer type {kind}")
        minimum = None if kind == "3" else 0
        if kind == "2":
            minimum = int(row.get("min_transfer_time", ""))
            if not 0 <= minimum <= 86400:
                raise ValueError("invalid transfer duration")
        return cls(
            row.get("from_route_id", ""),
            row.get("to_route_id", ""),
            row.get("from_trip_id", ""),
            row.get("to_trip_id", ""),
            minimum,
        )


@dataclass(frozen=True)
class Interchange:
    platforms: dict[str, tuple[str, ...]]
    inbound: dict[str, dict[str, list[Rule]]]
    by_trip: bool

    @classmethod
    def read(cls, stops, transfers):
        # Exclude entrances and interior nodes. Expanding a station for
        # boarding does not establish a path between all its platforms.
        members = {sid: [] for sid, r in stops.items() if r.get("location_type") == "1"}
        for sid, row in stops.items():
            if row.get("location_type", "") not in {"", "0"}:
                continue
            members[sid] = [sid]
            parent = row.get("parent_station")
            if parent:
                if parent not in stops or stops[parent].get("location_type") != "1":
                    raise ValueError(f"invalid parent station for {sid}")
                members[parent].append(sid)
        platforms = {
            sid: tuple(sorted(values)) for sid, values in members.items() if values
        }
        inbound = {}
        by_trip = False
        for row in transfers:
            a, b = row["from_stop_id"], row["to_stop_id"]
            if a not in platforms or b not in platforms:
                raise ValueError("unknown platform or station in transfer")
            rule = Rule.read(row)
            by_trip = by_trip or bool(rule.from_trip)
            for src in platforms[a]:
                for dst in platforms[b]:
                    inbound.setdefault(dst, {}).setdefault(src, []).append(rule)
        return cls(platforms, inbound, by_trip)

    def at(self, stop):
        if stop not in self.platforms:
            raise ValueError(f"unknown or nonboarding stop {stop}")
        return self.platforms[stop]

    def origins(self, stop):
        yield stop
        for other in self.inbound.get(stop, {}):
            if other != stop:
                yield other

    def seconds(self, src, dst, incoming, outgoing, buffer):
        rules = self.inbound.get(dst, {}).get(src, [])
        candidates = [r for r in rules if r.applies(incoming, outgoing)]
        if not candidates:
            return buffer if src == dst else None
        highest = max(r.specificity for r in candidates)
        times = {r.minimum for r in candidates if r.specificity == highest}
        if len(times) != 1:
            raise ValueError(f"conflicting transfer rules from {src} to {dst}")
        minimum = times.pop()
        if minimum is None:
            return None
        return max(buffer, minimum)
