import contextlib
import csv
import io
import unittest
from datetime import datetime
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory
from unittest.mock import patch

from journeys import Window
from junction import main
from timetable import load

START = "2026-07-18T00:55Z"
TRANSFER_HEADER = "from_stop_id,to_stop_id,transfer_type,min_transfer_time,from_route_id,to_route_id,from_trip_id,to_trip_id\n"


class Platforms(unittest.TestCase):
    def setUp(self):
        self.temp = self.enterContext(TemporaryDirectory())
        self.root = Path(self.temp) / "line"
        copytree("examples/coast", self.root)
        stops = self.root / "stops.txt"
        with stops.open() as stream:
            rows = list(csv.reader(stream))
        with stops.open("w") as stream:
            writer = csv.writer(stream)
            writer.writerow([*rows[0], "parent_station", "location_type"])
            for row in rows[1:]:
                writer.writerow([*row, "CENTRE" if row[0] == "JCT" else "", "0"])
            writer.writerow(["J2", "Junction upper", 0, 0, "CENTRE", 0])
            writer.writerow(["GATE", "Entrance", 0, 0, "CENTRE", 2])
            writer.writerow(["CENTRE", "Mill interchange", 0, 0, "", 1])
        calls = self.root / "stop_times.txt"
        calls.write_text(
            calls.read_text().replace("X9,JCT", "X9,J2").replace("X3,JCT", "X3,J2")
        )

    def window(self, rules):
        (self.root / "transfers.txt").write_text(TRANSFER_HEADER + rules)
        return Window(load(self.root), datetime.fromisoformat(START), 90)

    def test_station_joins_just_platforms(self):
        w = self.window("")
        self.assertEqual(w.feed.network.at("CENTRE"), ("J2", "JCT"))
        self.assertEqual({r.start for r in w.departures("CENTRE")}, {"J2", "JCT"})
        with self.assertRaises(ValueError):
            w.departures("GATE")
        self.assertEqual(len(w.journey("PIER", "HILL")), 1)

    def test_directed_minimum(self):
        for rules, want in [
            ("JCT,J2,2,240,,,,\n", "X9"),
            ("JCT,J2,2,241,,,,\n", "L2"),
            ("J2,JCT,2,0,,,,\n", "L2"),
            ("JCT,J2,2,0,,,,\n", "X3"),
        ]:
            with self.subTest(rules=rules):
                w = self.window(rules)
                self.assertEqual(
                    w.journey("PIER", "HILL", buffer=0)[-1].run.trip.code, want
                )

    def test_specific_trip_overrides_route(self):
        w = self.window("CENTRE,CENTRE,3,,,,,\nJCT,J2,2,0,N,X,,\nJCT,J2,3,,,,N5,X3\n")
        self.assertEqual(w.journey("PIER", "HILL", buffer=0)[-1].run.trip.code, "X9")
        self.assertEqual(w.journey("PIER", "HILL", buffer=5)[-1].run.trip.code, "L2")

    def test_later_arrival_can_be_the_only_permitted_route(self):
        with (self.root / "trips.txt").open("a") as out:
            out.write("N,sat,N6\n")
        with (self.root / "stop_times.txt").open("a") as out:
            out.write(
                "N6,PIER,1,01:11:00,01:11:00,0,1\nN6,JCT,2,01:25:00,01:25:00,1,0\n"
            )
        w = self.window("JCT,J2,2,0,,,N6,X9\n")
        path = w.journey("PIER", "HILL", buffer=2)
        self.assertEqual([r.run.trip.code for r in path], ["N6", "X9"])

    def test_no_same_platform_shortcut(self):
        w = self.window("JCT,JCT,3,,,,,\n")
        self.assertEqual(w.journey("PIER", "BAY")[0].run.trip.code, "N5")
        self.assertIsNone(
            w.feed.network.seconds("JCT", "JCT", w.runs[0].trip, w.runs[1].trip, 180)
        )

    def test_station_lookup_and_date_warning(self):
        (self.root / "feed_info.txt").write_text(
            "feed_start_date,feed_end_date\n20250101,20251231\n"
        )
        out = io.StringIO()
        err = io.StringIO()
        with (
            patch("sys.argv", ["junction.py", str(self.root), "--find", "interchange"]),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
        ):
            main()
        self.assertIn("CENTRE\tMill interchange\tJ2,JCT", out.getvalue())
        self.assertIn("does not overlap", err.getvalue())

    def test_unsupported_in_seat_transfer(self):
        with self.assertRaisesRegex(ValueError, "unsupported transfer"):
            self.window("JCT,J2,4,,,,,\n")
