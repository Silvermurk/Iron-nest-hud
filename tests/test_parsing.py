import unittest

from iron_nest_hud import parsing


class CleanTextTests(unittest.TestCase):
    def test_reference_reading(self):
        reading = parsing.parse("91.2° / 11.56km")
        self.assertIsNotNone(reading)
        self.assertAlmostEqual(reading.azimuth, 91.2)
        self.assertAlmostEqual(reading.distance_m, 11560.0)
        self.assertAlmostEqual(reading.distance_km, 11.56)

    def test_surrounded_by_other_hud_text(self):
        text = "AMMO 42\nHEADING 91.2° / 11.56km\nWIND 3"
        reading = parsing.parse(text)
        self.assertAlmostEqual(reading.azimuth, 91.2)
        self.assertAlmostEqual(reading.distance_m, 11560.0)

    def test_distance_already_in_metres(self):
        reading = parsing.parse("270.0° / 8400m")
        self.assertAlmostEqual(reading.distance_m, 8400.0)

    def test_comma_decimal_separator(self):
        reading = parsing.parse("91,2° / 11,56km")
        self.assertAlmostEqual(reading.azimuth, 91.2)
        self.assertAlmostEqual(reading.distance_m, 11560.0)

    def test_integer_values(self):
        reading = parsing.parse("90° / 12km")
        self.assertAlmostEqual(reading.azimuth, 90.0)
        self.assertAlmostEqual(reading.distance_m, 12000.0)


class NoisyOcrTests(unittest.TestCase):
    def test_degree_sign_read_as_letter_o(self):
        reading = parsing.parse("91.2o / 11.56km")
        self.assertAlmostEqual(reading.azimuth, 91.2)

    def test_zeros_read_as_letter_o(self):
        reading = parsing.parse("9O.O° / 1O.5Okm")
        self.assertAlmostEqual(reading.azimuth, 90.0)
        self.assertAlmostEqual(reading.distance_m, 10500.0)

    def test_ones_read_as_lowercase_l(self):
        reading = parsing.parse("9l.2° / ll.56km")
        self.assertAlmostEqual(reading.azimuth, 91.2)
        self.assertAlmostEqual(reading.distance_m, 11560.0)

    def test_slash_read_as_backslash(self):
        reading = parsing.parse("91.2° \\ 11.56 km")
        self.assertAlmostEqual(reading.distance_m, 11560.0)

    def test_separator_lost_entirely(self):
        reading = parsing.parse("91.2° 11.56km")
        self.assertAlmostEqual(reading.azimuth, 91.2)
        self.assertAlmostEqual(reading.distance_m, 11560.0)

    def test_missing_unit_falls_back_to_kilometres(self):
        reading = parsing.parse("91.2 / 11.56")
        self.assertAlmostEqual(reading.distance_m, 11560.0)

    def test_missing_unit_with_large_value_means_metres(self):
        reading = parsing.parse("91.2 / 11560")
        self.assertAlmostEqual(reading.distance_m, 11560.0)


class RejectionTests(unittest.TestCase):
    def test_empty_and_garbage(self):
        self.assertIsNone(parsing.parse(""))
        self.assertIsNone(parsing.parse("no numbers here at all"))

    def test_azimuth_out_of_range_is_rejected(self):
        self.assertIsNone(parsing.parse("991.2° / 11.56km"))

    def test_distance_out_of_range_is_rejected(self):
        self.assertIsNone(parsing.parse("91.2° / 999.9km"))

    def test_strict_parse_raises(self):
        with self.assertRaises(parsing.ParseError):
            parsing.parse_strict("nothing useful")


class RankingTests(unittest.TestCase):
    def test_decorated_match_beats_a_bare_one(self):
        text = "12 34\n91.2° / 11.56km"
        reading = parsing.parse(text)
        self.assertAlmostEqual(reading.azimuth, 91.2)
        self.assertAlmostEqual(reading.distance_m, 11560.0)

    def test_parse_all_returns_every_candidate(self):
        readings = parsing.parse_all("10 / 5km and 91.2° / 11.56km")
        self.assertGreaterEqual(len(readings), 2)
        self.assertAlmostEqual(readings[0].azimuth, 91.2)


if __name__ == "__main__":
    unittest.main()
