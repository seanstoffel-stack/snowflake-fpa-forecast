"""Unit tests for the consumption model. Run: python3 -m unittest snowpark/test_fpa_model.py
Requires data/ (python3 scripts/generate_data.py)."""
import os, sys, unittest
HERE = os.path.dirname(__file__)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import fpa_model as fm  # noqa: E402
import verify_local as vl  # noqa: E402

OP, DR = vl.opening(), vl.drivers()


def summ(**over):
    d = dict(DR); d.update(over)
    return fm.annual_summary(fm.run(d, OP))


class ModelTests(unittest.TestCase):
    def setUp(self):
        self.rows = fm.run(DR, OP)
        self.base = fm.annual_summary(self.rows)

    def test_shape(self):
        self.assertEqual(len(self.rows), 36)
        self.assertEqual([y["FISCAL_YEAR"] for y in self.base], [2027, 2028, 2029])

    def test_identities(self):
        for r in self.rows:
            self.assertAlmostEqual(r["PRODUCT_REV"], r["COMPUTE_REV"] + r["STORAGE_REV"] + r["TRANSFER_REV"] + r["AI_REV"], 2)
            self.assertAlmostEqual(r["TOTAL_REV"], r["PRODUCT_REV"] + r["SERVICES_REV"], 2)
            self.assertAlmostEqual(r["GROSS_PROFIT"], r["TOTAL_REV"] - r["PRODUCT_COGS"] - r["SERVICES_COGS"], 2)
            self.assertAlmostEqual(r["GAAP_OP_INCOME"], r["NONGAAP_OP_INCOME"] - r["SBC"], 2)
            self.assertLessEqual(r["CRPO"], r["RPO"] + 1e-6)
            self.assertGreaterEqual(r["DEFERRED_REV"], -1e-6)

    def test_deferred_revenue_roll(self):
        prev = sum(c["deferred_rev"] for c in OP["customers"])
        for r in self.rows:
            self.assertAlmostEqual(r["DEFERRED_REV"] - prev, r["DELTA_DEFERRED_REV"], 2)
            prev = r["DEFERRED_REV"]

    def test_base_numbers(self):
        y = self.base[0]
        self.assertAlmostEqual(y["PRODUCT_REV"], 57107685.52, delta=1)
        self.assertTrue(1.15 < y["NRR"] < 1.35)
        self.assertTrue(0.65 < y["PRODUCT_GROSS_MARGIN"] < 0.78)

    def test_scenario_directions(self):
        b = self.base[0]
        self.assertLess(summ(optimization_pct=0.15)[0]["PRODUCT_REV"], b["PRODUCT_REV"])
        self.assertLess(summ(optimization_pct=0.15)[0]["NRR"], b["NRR"])
        self.assertGreater(summ(price_change=0.05)[0]["PRODUCT_REV"], b["PRODUCT_REV"])
        self.assertGreater(summ(bc_mix_shift=0.2)[0]["PRODUCT_REV"], b["PRODUCT_REV"])
        h = summ(hosting_cost_change=0.10)[0]
        self.assertAlmostEqual(h["PRODUCT_REV"], b["PRODUCT_REV"], 2)
        self.assertLess(h["PRODUCT_GROSS_MARGIN"], b["PRODUCT_GROSS_MARGIN"])
        self.assertGreater(summ(ai_ramp=2.0)[0]["AI_REV"], b["AI_REV"])
        self.assertLess(summ(top_customer_downsell=0.5)[0]["PRODUCT_REV"], b["PRODUCT_REV"])


if __name__ == "__main__":
    unittest.main()
