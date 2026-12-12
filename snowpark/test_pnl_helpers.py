"""Tests for the app's shared helpers (streamlit/theme.py): number formatting and the Feb-Jan fiscal calendar.
Skipped when streamlit is not installed (it is only needed to import the module)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "streamlit"))
try:
    import theme as T
except Exception:  # streamlit missing (or shadowed by the repo folder name)
    T = None


@unittest.skipIf(T is None, "streamlit not installed")
class ThemeHelpers(unittest.TestCase):
    def test_money_format(self):
        self.assertEqual(T.fmt_num(1234567), "$1,235K")                    # $K is the only unit
        self.assertEqual(T.fmt_num(-1665889.56, "$K"), "($1,666K)")
        self.assertEqual(T.fmt_num(48329344.52, "$K", 1), "$48,329.3K")
        self.assertEqual(T.fmt_num(0, "$K"), "–")
        self.assertEqual(T.fmt_pct(-0.1329), "(13.3%)")

    def test_fiscal_calendar(self):
        self.assertEqual(T.fiscal_year("2026-02-01"), 2027)
        self.assertEqual(T.fiscal_year("2027-01-01"), 2027)
        self.assertEqual(T.fiscal_quarter("2026-08-01"), 3)
        self.assertEqual(T.fiscal_quarter("2027-01-01"), 4)
        self.assertEqual(T.period_label("2026-10-01", "Quarter"), "FY27 Q3")


if __name__ == "__main__":
    unittest.main()
