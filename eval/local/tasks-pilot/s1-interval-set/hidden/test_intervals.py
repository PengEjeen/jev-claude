import unittest

from intervals import IntervalSet


def make(*pairs):
    s = IntervalSet()
    for a, b in pairs:
        s.add(a, b)
    return s


class AddTest(unittest.TestCase):
    def test_empty(self):
        s = IntervalSet()
        self.assertEqual(s.intervals(), [])
        self.assertEqual(s.total_length(), 0)

    def test_disjoint_sorted(self):
        self.assertEqual(make((10, 12), (1, 3)).intervals(), [(1, 3), (10, 12)])

    def test_overlap_merges(self):
        self.assertEqual(make((1, 5), (3, 8)).intervals(), [(1, 8)])

    def test_touching_merges(self):
        self.assertEqual(make((1, 3), (3, 5)).intervals(), [(1, 5)])
        self.assertEqual(make((3, 5), (1, 3)).intervals(), [(1, 5)])

    def test_gap_of_one_does_not_merge(self):
        self.assertEqual(make((1, 3), (4, 5)).intervals(), [(1, 3), (4, 5)])

    def test_engulfs_many(self):
        s = make((1, 2), (4, 5), (7, 8), (20, 30))
        s.add(0, 9)
        self.assertEqual(s.intervals(), [(0, 9), (20, 30)])

    def test_bridges_two(self):
        s = make((1, 3), (6, 9))
        s.add(3, 6)
        self.assertEqual(s.intervals(), [(1, 9)])

    def test_add_inside_existing(self):
        s = make((0, 10))
        s.add(2, 4)
        self.assertEqual(s.intervals(), [(0, 10)])

    def test_empty_range_ignored(self):
        s = make((1, 3))
        s.add(7, 7)
        s.add(3, 3)
        self.assertEqual(s.intervals(), [(1, 3)])

    def test_negative_numbers(self):
        self.assertEqual(make((-5, -1), (-1, 2)).intervals(), [(-5, 2)])

    def test_reversed_raises(self):
        with self.assertRaises(ValueError):
            IntervalSet().add(5, 4)


class RemoveTest(unittest.TestCase):
    def test_split(self):
        s = make((0, 10))
        s.remove(3, 5)
        self.assertEqual(s.intervals(), [(0, 3), (5, 10)])

    def test_trim_left_and_right(self):
        s = make((0, 10))
        s.remove(-5, 2)
        s.remove(8, 20)
        self.assertEqual(s.intervals(), [(2, 8)])

    def test_exact(self):
        s = make((0, 10), (20, 30))
        s.remove(0, 10)
        self.assertEqual(s.intervals(), [(20, 30)])

    def test_spanning_several(self):
        s = make((0, 4), (6, 9), (12, 20))
        s.remove(2, 15)
        self.assertEqual(s.intervals(), [(0, 2), (15, 20)])

    def test_touching_removal_changes_nothing(self):
        s = make((5, 10))
        s.remove(0, 5)
        s.remove(10, 12)
        self.assertEqual(s.intervals(), [(5, 10)])

    def test_missing_and_empty(self):
        s = make((5, 10))
        s.remove(20, 30)
        s.remove(7, 7)
        self.assertEqual(s.intervals(), [(5, 10)])

    def test_reversed_raises(self):
        with self.assertRaises(ValueError):
            make((1, 2)).remove(3, 1)

    def test_add_after_split_remerges(self):
        s = make((0, 10))
        s.remove(4, 6)
        s.add(4, 6)
        self.assertEqual(s.intervals(), [(0, 10)])


class QueryTest(unittest.TestCase):
    def test_contains_is_half_open(self):
        s = make((2, 5))
        self.assertFalse(s.contains(1))
        self.assertTrue(s.contains(2))
        self.assertTrue(s.contains(4))
        self.assertFalse(s.contains(5))
        self.assertIn(3, s)
        self.assertNotIn(5, s)

    def test_total_length(self):
        self.assertEqual(make((0, 3), (10, 14), (2, 5)).total_length(), 9)

    def test_intervals_returns_copy(self):
        s = make((1, 2))
        s.intervals().append((9, 10))
        self.assertEqual(s.intervals(), [(1, 2)])

    def test_gaps(self):
        s = make((2, 4), (6, 8))
        self.assertEqual(s.gaps(0, 10), [(0, 2), (4, 6), (8, 10)])

    def test_gaps_clipped(self):
        s = make((2, 4), (6, 8))
        self.assertEqual(s.gaps(3, 7), [(4, 6)])
        self.assertEqual(s.gaps(2, 4), [])
        self.assertEqual(s.gaps(9, 12), [(9, 12)])

    def test_gaps_empty_set_and_empty_window(self):
        self.assertEqual(IntervalSet().gaps(1, 5), [(1, 5)])
        self.assertEqual(make((1, 2)).gaps(4, 4), [])

    def test_gaps_reversed_raises(self):
        with self.assertRaises(ValueError):
            IntervalSet().gaps(5, 1)


if __name__ == "__main__":
    unittest.main()
