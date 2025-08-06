import subprocess
import sys
import unittest
from dataclasses import replace
from datetime import datetime

from journeys import Window
from timetable import load

START = "2026-07-18T00:55:00+00:00"


class Journeys(unittest.TestCase):
    def setUp(self):
        self.feed = load("examples/coast")
        self.start = datetime.fromisoformat(START)
        self.window = Window(self.feed, self.start, 90)

    def test_after_midnight(self):
        rows = self.window.departures("PIER")
        self.assertEqual(
            [(r.run.trip.code, r.run.day.day, r.depart.minute) for r in rows],
            [("L2", 18, 2), ("N5", 17, 10)],
        )
        self.assertEqual(self.window.departures("HILL"), [])

    def test_buffer_changes_the_best_route(self):
        for buffer, expected in [
            (1, ["N5", "X3"]),
            (3, ["N5", "X9"]),
            (4, ["N5", "X9"]),
            (5, ["L2"]),
        ]:
            plan = self.window.journey("PIER", "HILL", buffer=buffer)
            self.assertEqual([r.run.trip.code for r in plan], expected)
        direct = self.window.journey("PIER", "HILL", changes=0)
        self.assertEqual([r.run.trip.code for r in direct], ["L2"])

    def test_permutation_independent(self):
        other = Window(replace(self.feed, trips=self.feed.trips[::-1]), self.start, 90)
        self.assertEqual(
            other.journey("PIER", "HILL"), self.window.journey("PIER", "HILL")
        )

    def test_horizon_boundaries(self):
        for length, count in [(14, 1), (15, 2)]:
            w = Window(self.feed, self.start, length)
            self.assertEqual(len(w.departures("PIER")), count)
        for length, legs in [(46, 0), (47, 2)]:
            w = Window(self.feed, self.start, length)
            self.assertEqual(len(w.journey("PIER", "HILL")), legs)

    def test_removed_service(self):
        w = Window(self.feed, datetime.fromisoformat("2026-07-25T02:55:00+02:00"), 90)
        self.assertEqual([r.run.trip.code for r in w.departures("PIER")], ["L2"])

    def test_invalid_queries(self):
        with self.assertRaises(ValueError):
            Window(self.feed, self.start.replace(tzinfo=None), 10)
        with self.assertRaises(ValueError):
            self.window.departures("unknown")
        with self.assertRaises(ValueError):
            self.window.journey("PIER", "HILL", buffer=-1)
        with self.assertRaises(ValueError):
            self.window.journey("PIER", "PIER")

    def test_cli_return_codes(self):
        for flags, code in [([], 0), (["--minutes", "6"], 1), (["--changes", "2"], 2)]:
            result = subprocess.run(
                [
                    sys.executable,
                    "junction.py",
                    "examples/coast",
                    "PIER",
                    START,
                    *flags,
                ],
                capture_output=True,
                check=False,
                text=True,
            )
            self.assertEqual(result.returncode, code)
            if code:
                self.assertEqual(result.stdout, "")
            else:
                self.assertIn("N5\tWest Bay", result.stdout)
