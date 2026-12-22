import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / name) for name in ("catalog", "orders", "billing")]

import app as catalog  # noqa: E402


class ModulesTest(unittest.TestCase):
    def test_catalog_item(self):
        self.assertEqual(catalog.item(), "book")
