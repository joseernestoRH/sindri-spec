import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "api"), str(ROOT / "web")]

from app import health  # noqa: E402
import app as web  # noqa: E402


class MonorepoTest(unittest.TestCase):
    def test_both_modules_answer(self):
        self.assertEqual(health(), "ok")
        self.assertEqual(web.page(), "catalogue")
