import sys
import unittest
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from pricing.discount import apply_discount  # noqa: E402


class DiscountTest(unittest.TestCase):
    def test_discount(self):
        self.assertEqual(apply_discount(Decimal("99.99"), Decimal("10")), Decimal("89.99"))

    def test_invalid_percent(self):
        with self.assertRaises(ValueError):
            apply_discount(Decimal("10"), Decimal("101"))
