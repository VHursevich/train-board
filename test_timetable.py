import unittest
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
from zoneinfo import ZoneInfo

from timetable import Calendar, load, zero

SAMPLE = Path("examples/coast")


class Timetable(unittest.TestCase):
    def test_calendar(self):
        f = load(SAMPLE)
        self.assertTrue(f.calendar.active("week", date(2026, 7, 17)))
        self.assertFalse(f.calendar.active("week", date(2026, 7, 24)))
        self.assertTrue(f.calendar.active("special", date(2026, 7, 18)))
        self.assertFalse(f.calendar.active("special", date(2026, 7, 25)))
        self.assertFalse(f.calendar.active("sat", date(2027, 1, 2)))

    def test_calendar_dates_alone(self):
        cal = Calendar.read(
            [], [{"service_id": "B", "date": "20260718", "exception_type": "1"}]
        )
        self.assertTrue(cal.active("B", date(2026, 7, 18)))
        self.assertFalse(cal.active("B", date(2026, 7, 19)))

    def test_dst(self):
        zone = ZoneInfo("America/New_York")
        # Spring noon is UTC-4. Autumn noon is UTC-5.
        self.assertEqual(zero(date(2026, 3, 8), zone).hour, 4)
        self.assertEqual(zero(date(2026, 11, 1), zone).hour, 5)

    def test_zip_reader(self):
        with TemporaryDirectory() as work:
            path = Path(work) / "sample.zip"
            with ZipFile(path, "w") as archive:
                for file in SAMPLE.iterdir():
                    archive.write(file, file.name)
            self.assertEqual(load(path), load(SAMPLE))
            with ZipFile(path, "a") as archive:
                archive.writestr("frequencies.txt", "trip_id\n")
            with self.assertRaisesRegex(ValueError, "frequency"):
                load(path)

    def test_malformed_rows(self):
        for before, after in [
            ("N5,JCT,20", "N5,JCT,10"),
            ("25:10:00", "48:10:00"),
            ("N5,JCT", "N5,MISSING"),
            ("01:58:00", "00:58:00"),
            ("25:42:00,1,0", "25:42:00,1,8"),
        ]:
            with self.subTest(after=after), TemporaryDirectory() as work:
                for file in SAMPLE.iterdir():
                    (Path(work) / file.name).write_text(
                        file.read_text().replace(before, after)
                    )
                with self.assertRaises(ValueError):
                    load(work)
