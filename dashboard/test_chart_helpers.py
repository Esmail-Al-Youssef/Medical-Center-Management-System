"""اختبارات دوال dashboard/chart_helpers.py. لا تحتاج قاعدة بيانات ولا Django."""

import unittest

from dashboard import chart_helpers as ch


class PctChangeTests(unittest.TestCase):
    def test_no_previous_period_means_no_percentage(self):
        self.assertIsNone(ch.pct_change(5, 0))
        self.assertIsNone(ch.pct_change(0, 0))

    def test_growth_decline_and_flat(self):
        self.assertEqual(ch.pct_change(112, 100), {"value": 12, "direction": "up"})
        self.assertEqual(ch.pct_change(75, 100), {"value": 25, "direction": "down"})
        self.assertEqual(ch.pct_change(100, 100), {"value": 0, "direction": "flat"})


class CompletionAndGenderTests(unittest.TestCase):
    def test_completion_rate(self):
        self.assertEqual(ch.completion_rate(3, 4), 75)
        self.assertEqual(ch.completion_rate(0, 0), 0)

    def test_gender_split_none_without_patients(self):
        self.assertIsNone(ch.gender_split(0, 0))

    def test_gender_split_sums_to_100(self):
        split = ch.gender_split(5, 3)
        self.assertEqual(split["total"], 8)
        self.assertEqual(split["male_pct"] + split["female_pct"], 100)


class DonutTests(unittest.TestCase):
    def test_empty_or_zero_returns_no_segments(self):
        self.assertEqual(ch.build_donut_segments([]), [])
        self.assertEqual(ch.build_donut_segments([("a", 0)]), [])

    def test_segments_cover_whole_ring_with_cumulative_offsets(self):
        segs = ch.build_donut_segments([("a", 50), ("b", 30), ("c", 20)])
        self.assertEqual([s["count"] for s in segs], [50, 30, 20])
        self.assertAlmostEqual(sum(s["pct"] for s in segs), 100, delta=0.05)
        self.assertEqual(segs[0]["offset"], 0)
        self.assertAlmostEqual(segs[1]["offset"], segs[0]["pct"], delta=0.01)

    def test_tail_is_grouped_as_other(self):
        data = [(str(i), 10 - i) for i in range(8)]
        segs = ch.build_donut_segments(data, max_segments=5)
        self.assertEqual(len(segs), 6)
        self.assertEqual(segs[-1]["label"], "أخرى")
        self.assertEqual(sum(s["count"] for s in segs), sum(c for _, c in data))


class LineSeriesTests(unittest.TestCase):
    def test_all_zero_series_flags_no_data(self):
        series = ch.build_line_series([("a", 0), ("b", 0), ("c", 0)])
        self.assertFalse(series["has_data"])
        self.assertEqual(series["total"], 0)

    def test_geometry_stays_inside_canvas_and_orders_left_to_right(self):
        series = ch.build_line_series([("a", 1), ("b", 4), ("c", 2), ("d", 0)], width=300, height=110, pad=14)
        self.assertTrue(series["has_data"])
        xs = [p["x"] for p in series["points"]]
        self.assertEqual(xs, sorted(xs))
        for p in series["points"]:
            self.assertTrue(14 <= p["x"] <= 286)
            self.assertTrue(14 <= p["y"] <= 96)
        top = min(series["points"], key=lambda p: p["y"])
        self.assertEqual(top["count"], 4)

    def test_empty_input(self):
        series = ch.build_line_series([])
        self.assertEqual(series["line"], "")
        self.assertFalse(series["has_data"])


if __name__ == "__main__":
    unittest.main()
