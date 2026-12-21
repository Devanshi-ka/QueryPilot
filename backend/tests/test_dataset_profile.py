"""Check the standalone CSV column profiler."""

from datetime import date
from decimal import Decimal
import unittest

from backend.app.dataset_profile import ColumnProfiler, MAX_TRACKED_VALUE_LENGTH


def summarize(values):
    profiler = ColumnProfiler(" Header ")
    for value in values:
        profiler.add(value)
    return profiler.finish(len(values))


class ColumnProfilerTests(unittest.TestCase):
    def test_integers_and_missing_cells(self):
        profile = summarize([" 2 ", "-4", "+8", "", " \t", "0"])
        self.assertEqual(profile.label, " Header ")
        self.assertEqual(profile.data_type, "Numbers")
        self.assertEqual((profile.record_count, profile.empty_count, profile.non_empty_count), (6, 2, 4))
        self.assertEqual(profile.distinct_count, 4)
        self.assertEqual((profile.numbers.minimum, profile.numbers.maximum, profile.numbers.average),
                         (Decimal(-4), Decimal(8), Decimal("1.5")))

    def test_decimal_average_retains_precision(self):
        profile = summarize(["999999999999999999.000000000001", "999999999999999999.000000000003"])
        self.assertEqual(profile.data_type, "Numbers")
        self.assertEqual(profile.numbers.minimum, Decimal("999999999999999999.000000000001"))
        self.assertEqual(profile.numbers.maximum, Decimal("999999999999999999.000000000003"))
        self.assertEqual(profile.numbers.average, Decimal("999999999999999999.000000000002"))
        self.assertEqual(summarize([".5", "-0.25"]).numbers.average, Decimal("0.125"))

    def test_identifiers_and_uncertain_numbers_stay_text(self):
        for values in (["00123", "0089"], ["1e3", "1,000"], ["NaN", "Infinity"]):
            with self.subTest(values=values):
                profile = summarize(values)
                self.assertEqual(profile.data_type, "Text")
                self.assertIsNone(profile.numbers)

    def test_iso_dates_use_valid_calendar_values(self):
        profile = summarize(["2024-02-29", "", " 2023-12-24 ", "2024-04-05"])
        self.assertEqual(profile.data_type, "Dates")
        self.assertEqual(profile.dates.earliest, date(2023, 12, 24))
        self.assertEqual(profile.dates.latest, date(2024, 4, 5))
        self.assertIsNone(profile.numbers)
        for values in (["01/02/2024", "02/03/2024"], ["2023-02-29"], ["2024-01", "2024-02"]):
            with self.subTest(values=values):
                self.assertEqual(summarize(values).data_type, "Text")

    def test_mixed_types_omit_number_and_date_statistics(self):
        for values in (["8", "unavailable"], ["2024-05-01", "TBD"], ["2024-05-01", "3"]):
            with self.subTest(values=values):
                profile = summarize(values)
                self.assertEqual(profile.data_type, "Mixed values")
                self.assertEqual(profile.distinct_count, 2)
                self.assertIsNone(profile.numbers)
                self.assertIsNone(profile.dates)
                self.assertIsNone(profile.frequent_values)

    def test_empty_and_header_only_columns(self):
        for values in ([], ["", "  ", "\t"]):
            profile = summarize(values)
            self.assertEqual(profile.data_type, "No values")
            self.assertEqual(profile.empty_count, len(values))
            self.assertEqual(profile.non_empty_count, 0)
            self.assertEqual(profile.distinct_count, 0)

    def test_text_values_are_exact_and_frequency_has_stable_ties_and_a_five_item_limit(self):
        profile = summarize(["b", "B", "b ", "a", "b", "a", "z", "x", "  "])
        self.assertEqual(profile.data_type, "Text")
        self.assertEqual(profile.distinct_count, 6)
        self.assertEqual([(item.value, item.count) for item in profile.frequent_values],
                         [("a", 2), ("b", 2), ("B", 1), ("b ", 1), ("x", 1)])

    def test_high_cardinality_and_long_values_do_not_return_partial_counts(self):
        for values in (
            (f"key-{index:05d}" for index in range(50_000)),
            [f"{'東京' * 50}-{index}" for index in range(100)],
            ["short", "x" * (MAX_TRACKED_VALUE_LENGTH + 1)],
        ):
            profiler = ColumnProfiler("Examples")
            for value in values:
                profiler.add(value)
            profile = profiler.finish(profiler.filled)
            self.assertEqual(profile.data_type, "Text")
            self.assertIsNone(profile.distinct_count)
            self.assertIsNone(profile.frequent_values)
            self.assertIsNone(profiler.counts)
