import unittest
from decimal import Decimal

from colombia_indicators.models import decimal_value


class DecimalValueTests(unittest.TestCase):
    def test_supported_number_formats(self):
        cases = (
            ("3.530,93", Decimal("3530.93")),
            ("1,18", Decimal("1.18")),
            ("318,966.77", Decimal("318966.77")),
            ("318966.77", Decimal("318966.77")),
            (Decimal("2.5"), Decimal("2.5")),
        )
        for raw, expected in cases:
            with self.subTest(raw=raw):
                self.assertEqual(decimal_value(raw), expected)

    def test_rejects_non_finite_values(self):
        with self.assertRaises(ValueError):
            decimal_value("NaN")
