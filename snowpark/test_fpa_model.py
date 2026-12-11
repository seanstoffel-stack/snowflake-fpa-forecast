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
        self.assertEqual([y["FISCAL_YEAR"] for y in self.base], [2028, 2029, 2030])
        self.assertEqual(self.rows[0]["PERIOD"], "2027-02-01")
        self.assertEqual(self.rows[-1]["PERIOD"], "2030-01-01")
        self.assertEqual([r["FISCAL_QUARTER"] for r in self.rows[:12]], [1, 1, 1, 2, 2, 2, 3, 3, 3, 4, 4, 4])
        self.assertEqual(list(self.rows[0]), fm.OUTPUT_COLUMNS)

    def test_identities(self):
        for r in self.rows:
            self.assertAlmostEqual(r["PRODUCT_REV"], r["COMPUTE_REV"] + r["STORAGE_REV"] + r["TRANSFER_REV"] + r["AI_REV"], 2)
            self.assertAlmostEqual(r["TOTAL_REV"], r["PRODUCT_REV"] + r["SERVICES_REV"], 2)
            self.assertAlmostEqual(r["GROSS_PROFIT"], r["TOTAL_REV"] - r["PRODUCT_COGS"] - r["SERVICES_COGS"], 2)
            adj = (r["SBC"] + r["AMORT_COGS_PRODUCT"] + r["AMORT_SM"] + r["AMORT_RND"] + r["ACQ_EXPENSE"]
                   + r["RESTRUCTURING"] + r["IMPAIRMENT"])
            self.assertAlmostEqual(r["GAAP_OP_INCOME"], r["NONGAAP_OP_INCOME"] - adj, 2)
            self.assertAlmostEqual(r["SBC"], r["SBC_COGS_PRODUCT"] + r["SBC_COGS_SERVICES"] + r["SBC_SM"] + r["SBC_RND"] + r["SBC_GA"], 2)
            # GAAP lines tie to operating income
            gaap_cost = r["GAAP_PRODUCT_COGS"] + r["GAAP_SERVICES_COGS"] + r["GAAP_SM_OPEX"] + r["GAAP_RND_OPEX"] + r["GAAP_GA_OPEX"]
            self.assertAlmostEqual(r["TOTAL_REV"] - gaap_cost, r["GAAP_OP_INCOME"], 2)
            self.assertAlmostEqual(r["GAAP_NET_INCOME"] - r["NONGAAP_NET_INCOME"], -adj, 2)
            self.assertAlmostEqual(r["ADJUSTED_FCF"], r["FREE_CASH_FLOW"] + r["PAYROLL_TAX_EQUITY"], 2)
            self.assertLessEqual(r["CRPO"], r["RPO"] + 1e-6)
            self.assertGreaterEqual(r["DEFERRED_REV"], -1e-6)

    def test_deferred_revenue_roll(self):
        prev = sum(c["deferred_rev"] for c in OP["customers"])
        for r in self.rows:
            self.assertAlmostEqual(r["DEFERRED_REV"] - prev, r["DELTA_DEFERRED_REV"], 2)
            prev = r["DEFERRED_REV"]

    def test_base_numbers(self):
        y = self.base[0]
        self.assertAlmostEqual(y["PRODUCT_REV"], 60691716.15, delta=1)
        self.assertTrue(1.15 < y["NRR"] < 1.35)

    def test_margin_calibration(self):
        """Calibrated to the shape of Snowflake's Q3 FY27 release."""
        for y in self.base:
            self.assertTrue(0.70 < y["PRODUCT_GROSS_MARGIN"] < 0.75)           # non-GAAP product GM ~72.6%
            self.assertTrue(0.01 < y["PRODUCT_GROSS_MARGIN"] - y["GAAP_PRODUCT_GROSS_MARGIN"] < 0.05)   # SBC + amortization gap ~3.4 pts
            self.assertTrue(0.14 < y["NONGAAP_OP_MARGIN"] < 0.19)              # non-GAAP operating margin ~15-17%
            self.assertLess(y["GAAP_OP_MARGIN"], 0)                            # GAAP operating loss
            self.assertTrue(0.25 < y["SBC_PCT_REV"] < 0.29)                    # SBC-related charges ~27% of revenue

    def test_actuals_bridge(self):
        a = vl.pnl_actuals()
        self.assertTrue(-0.20 < a[2027]["gaap_om"] < -0.08)
        self.assertTrue(0.14 < a[2027]["ng_om"] < 0.19)
        self.assertGreater(a[2026]["adj_ACQ"], 600000)       # acquisition (Feb 2025 = FY2026) deal costs
        self.assertEqual(a[2027]["adj_RESTR"], 185000)        # unbudgeted June 2026 (Q2) restructuring charge
        gaap, adj, ng = vl.q3_bridge()
        self.assertAlmostEqual(gaap + sum(adj.values()), ng, 2)
        self.assertLess(gaap, 0)
        self.assertGreater(ng, 0)

    def test_scenario_directions(self):
        b = self.base[0]
        self.assertLess(summ(optimization_pct=0.15)[0]["PRODUCT_REV"], b["PRODUCT_REV"])
        self.assertLess(summ(optimization_pct=0.15)[0]["NRR"], b["NRR"])
        self.assertLess(summ(optimization_pct=0.15)[0]["NONGAAP_OP_MARGIN"], b["NONGAAP_OP_MARGIN"])
        self.assertGreater(summ(price_change=0.05)[0]["PRODUCT_REV"], b["PRODUCT_REV"])
        self.assertGreater(summ(bc_mix_shift=0.2)[0]["PRODUCT_REV"], b["PRODUCT_REV"])
        h = summ(hosting_cost_change=0.10)[0]
        self.assertAlmostEqual(h["PRODUCT_REV"], b["PRODUCT_REV"], 2)
        self.assertLess(h["PRODUCT_GROSS_MARGIN"], b["PRODUCT_GROSS_MARGIN"])
        self.assertGreater(summ(ai_ramp=2.0)[0]["AI_REV"], b["AI_REV"])
        self.assertLess(summ(top_customer_downsell=0.5)[0]["PRODUCT_REV"], b["PRODUCT_REV"])


if __name__ == "__main__":
    unittest.main()
