import unittest

from iron_nest_hud import ballistics


class ElevationTests(unittest.TestCase):
    def test_matches_the_reference_example(self):
        # 11.56 km is the reading the tool was built around.
        self.assertAlmostEqual(ballistics.elevation_for(11560, 5), 27.744, places=3)
        self.assertAlmostEqual(ballistics.elevation_for(11560, 4), 34.68, places=2)

    def test_scales_linearly_with_distance(self):
        self.assertAlmostEqual(ballistics.elevation_for(2000, 1), 24.0)
        self.assertAlmostEqual(ballistics.elevation_for(4000, 1), 48.0)

    def test_rejects_bad_input(self):
        for distance in (0, -1, float("inf"), float("nan")):
            with self.assertRaises(ballistics.BallisticsError):
                ballistics.elevation_for(distance, 1)
        with self.assertRaises(ballistics.BallisticsError):
            ballistics.elevation_for(1000, 0)


class BestSolutionTests(unittest.TestCase):
    def test_reference_example_picks_five_charges(self):
        best = ballistics.best_solution(11560)
        self.assertEqual(best.charges, 5)
        self.assertAlmostEqual(best.elevation, 27.744, places=3)

    def test_exact_hit_on_target(self):
        # 30 deg at p=3 means distance = 30 * 3 / 0.012
        best = ballistics.best_solution(7500)
        self.assertEqual(best.charges, 3)
        self.assertAlmostEqual(best.elevation, 30.0)
        self.assertEqual(best.delta, 0.0)

    def test_short_range_uses_a_single_charge(self):
        best = ballistics.best_solution(1000)
        self.assertEqual(best.charges, 1)
        self.assertAlmostEqual(best.elevation, 12.0)
        self.assertFalse(best.comfortable)

    def test_long_range_saturates_at_max_charges(self):
        best = ballistics.best_solution(20000)
        self.assertEqual(best.charges, 6)
        self.assertAlmostEqual(best.elevation, 40.0)

    def test_ties_prefer_more_charges(self):
        # p=1 -> 20 deg, p=... construct a tie around the 30 deg target.
        # distance where p=2 gives 25 and p=1 gives 50 is not a tie; instead
        # use a custom target that sits exactly between two options.
        best = ballistics.best_solution(6000, target=45.0, max_charges=2)
        # p=1 -> 72, p=2 -> 36; 36 is closer to 45.
        self.assertEqual(best.charges, 2)

        tie = ballistics.best_solution(6000, target=54.0, max_charges=2)
        # p=1 -> 72 (delta 18), p=2 -> 36 (delta 18) -> larger charge wins.
        self.assertEqual(tie.charges, 2)

    def test_all_options_are_returned_in_order(self):
        options = ballistics.all_solutions(11560)
        self.assertEqual([o.charges for o in options], [1, 2, 3, 4, 5, 6])
        self.assertAlmostEqual(options[0].elevation, 138.72, places=2)

    def test_custom_magic_constant(self):
        # Doubling the constant doubles the charge count needed for 30 deg.
        best = ballistics.best_solution(11560, magic=0.024, max_charges=12)
        self.assertEqual(best.charges, 9)
        self.assertAlmostEqual(best.elevation, 30.827, places=3)


if __name__ == "__main__":
    unittest.main()
