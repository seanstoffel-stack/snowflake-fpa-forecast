"""Local tests: python3 -m unittest discover -s snowpark"""
import os, sys, unittest
sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import fpa_model as fm  # noqa: E402
import verify_local as v  # noqa: E402


class ModelTest(unittest.TestCase):
    def setUp(self):
        self.d, self.op = v.drivers(), v.opening_balances()

    def test_base_numbers(self):
        y = fm.annual_summary(fm.run(self.d, self.op))
        self.assertAlmostEqual(y[0]["TOTAL_REV"], 32432425.41, delta=5)
        self.assertAlmostEqual(y[0]["EBITDA"], -2269954.01, delta=5)
        self.assertAlmostEqual(y[2]["ENDING_CASH"], 10909375.12, delta=5)

    def test_identities(self):
        for r in fm.run(self.d, self.op):
            self.assertAlmostEqual(r["END_ARR"], r["BEGIN_ARR"] + r["NEW_ARR"] + r["EXPANSION_ARR"] - r["CONTRACTION_ARR"] - r["CHURN_ARR"], places=4)
            self.assertAlmostEqual(r["GROSS_PROFIT"] - r["TOTAL_OPEX"], r["EBITDA"], places=4)

    def test_higher_tariff_hurts_lane_a_only(self):
        hi = dict(self.d, tariff_rate=0.5)
        a = fm.annual_summary(fm.run(self.d, self.op))[0]["EBITDA"]
        b = fm.annual_summary(fm.run(hi, self.op))[0]["EBITDA"]
        self.assertLess(b, a)
        lb = fm.annual_summary(fm.run(dict(hi, sourcing_lane=1), self.op))[0]["TARIFF_COST"]
        self.assertEqual(lb, 0.0)

    def test_breakeven(self):
        be = fm.breakeven_tariff(self.d)
        self.assertAlmostEqual(be["breakeven_ex_setup"], 0.0687, places=4)
        self.assertAlmostEqual(be["breakeven_full"], 0.1197, places=4)
        at_be = dict(self.d, tariff_rate=be["breakeven_ex_setup"])
        lc = fm._lane_costs(at_be)
        units = {p: self.d["units_" + p.lower()] for p in fm.PRODUCTS}
        self.assertAlmostEqual(sum(units[p] * lc[p]["landed_a"] for p in units),
                               sum(units[p] * lc[p]["landed_b"] for p in units), delta=1)


if __name__ == "__main__":
    unittest.main()
