import io, unittest
from board import seconds, upcoming


class Rail(unittest.TestCase):
    def test_midnight(self):
        s = io.StringIO(
            "trip,departure\nB,25:10:00\nA,23:58:00\nC,00:01:00\nD,23:55:01"
        )
        self.assertEqual(upcoming(s, "23:55:00", 75), [(1, "D"), (3, "A"), (75, "B")])

    def test_format(self):
        for bad in ["12:60:00", "4:4:00", None, "bad"]:
            self.assertRaises(ValueError, seconds, bad)
