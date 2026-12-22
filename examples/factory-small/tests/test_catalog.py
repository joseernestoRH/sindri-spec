import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from catalog import title  # noqa: E402


class CatalogTest(unittest.TestCase):
    def test_title_strips_and_capitalizes(self):
        self.assertEqual(title("  sindri "), "Sindri")
