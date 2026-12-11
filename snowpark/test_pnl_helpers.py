"""Tests for the pure pandas helpers in streamlit/fpa_app.py (GAAP vs non-GAAP frames, period grains, statement layout).
The helper block is exec'd with a stubbed streamlit module. Run: python3 -m unittest snowpark/test_pnl_helpers.py"""
import os, sys, types, unittest
HERE = os.path.dirname(__file__)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import fpa_model as fm  # noqa: E402
import verify_local as vl  # noqa: E402

try:
    import pandas as pd
except ImportError:  # pragma: no cover
    pd = None


@unittest.skipIf(pd is None, "pandas not installed")
class HelperTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        src = open(os.path.join(HERE, "..", "streamlit", "fpa_app.py")).read()
        block = src[src.index("VERSIONS = {"):src.index("with tab_gaap:")]
        st = types.SimpleNamespace(cache_data=lambda **kw: (lambda f: f))
        cls.ns = {"pd": pd, "st": st, "PLAN": fm.DEFAULT_DRIVERS, "query": None}
        exec(block, cls.ns)
        rows = fm.run(vl.drivers(), vl.opening())
        cls.df = pd.DataFrame(rows)
        cls.pnl, cls.adj = cls.ns["frames_from_forecast"](cls.df, "FORECAST_BASE")

    def test_nongaap_ties_to_model(self):
        agg = self.ns["aggregate"](self.pnl, "AMOUNT_USD", ["BASIS", "PNL_LINE"], "Fiscal year")
        for label, fy in (("FY2028", 2028), ("FY2029", 2029)):
            t = self.ns["pnl_table"](agg, label)
            y = [r for r in self.df.to_dict("records") if r["FISCAL_YEAR"] == fy]
            self.assertAlmostEqual(t.loc["Operating income (loss)", "GAAP"], sum(r["GAAP_OP_INCOME"] for r in y), 0)
            self.assertAlmostEqual(t.loc["Operating income (loss)", "NON_GAAP"], sum(r["NONGAAP_OP_INCOME"] for r in y), 0)
            self.assertAlmostEqual(t.loc["Net income (loss)", "NON_GAAP"], sum(r["NONGAAP_NET_INCOME"] for r in y), 0)

    def test_bridge_adjustments_sum_to_gap(self):
        agg = self.ns["aggregate"](self.adj, "AMOUNT_USD", ["ADJ_TYPE"], "Quarter")
        q = agg[agg["PERIOD_LABEL"] == "FY2028 Q3"]["AMOUNT_USD"].sum()
        rows = [r for r in self.df.to_dict("records") if r["FISCAL_YEAR"] == 2028 and r["FISCAL_QUARTER"] == 3]
        self.assertAlmostEqual(q, sum(r["NONGAAP_OP_INCOME"] - r["GAAP_OP_INCOME"] for r in rows), 0)

    def test_ttm_is_rolling_twelve_months(self):
        ttm = self.ns["aggregate"](self.pnl[self.pnl["BASIS"] == "GAAP"], "AMOUNT_USD", ["PNL_LINE"], "TTM")
        last = ttm[(ttm["PERIOD_LABEL"] == "TTM to 2028-01") & (ttm["PNL_LINE"] == "Product revenue")]["AMOUNT_USD"].sum()
        self.assertAlmostEqual(last, sum(r["PRODUCT_REV"] for r in self.df.to_dict("records") if r["FISCAL_YEAR"] == 2028), 0)

    def test_period_grains(self):
        ns = self.ns
        self.assertEqual(len(ns["period_choices"](self.pnl, "AMOUNT_USD", "Month")), 36)
        self.assertEqual(len(ns["period_choices"](self.pnl, "AMOUNT_USD", "Quarter")), 12)
        self.assertEqual(len(ns["period_choices"](self.pnl, "AMOUNT_USD", "Fiscal year")), 3)
        self.assertEqual(len(ns["period_choices"](self.pnl, "AMOUNT_USD", "TTM")), 25)


if __name__ == "__main__":
    unittest.main()
