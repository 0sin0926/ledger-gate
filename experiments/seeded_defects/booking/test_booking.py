import datetime as dt
import unittest

from booking import Booking

D = dt.datetime(2026, 12, 1)


class BookingTest(unittest.TestCase):
    def test_reserve_and_list(self):
        b = Booking()
        rid = b.reserve("A", "kim", D.replace(hour=10), D.replace(hour=12))
        self.assertEqual([r["id"] for r in b.list_for_room("A")], [rid])

    def test_same_start_conflict(self):
        b = Booking()
        b.reserve("A", "kim", D.replace(hour=10), D.replace(hour=11))
        with self.assertRaises(ValueError):
            b.reserve("A", "lee", D.replace(hour=10), D.replace(hour=11))

    def test_cancel(self):
        b = Booking()
        rid = b.reserve("B", "kim", D.replace(hour=14), D.replace(hour=15))
        b.cancel(rid, "kim", D.replace(hour=9))
        self.assertEqual(b.list_for_room("B"), [])


if __name__ == "__main__":
    unittest.main()
