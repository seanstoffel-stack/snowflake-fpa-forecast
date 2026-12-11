"""Snowflake-side input loader embedded into sql/06 by scripts/build_snowpark_sql.py (uses names from fpa_model)."""
COLS = ["PERIOD", "FISCAL_YEAR", "COMPUTE_REV", "STORAGE_REV", "TRANSFER_REV", "AI_REV", "PRODUCT_REV",
        "SERVICES_REV", "TOTAL_REV", "CREDITS", "STORAGE_TB", "HOSTING_COGS", "AI_COGS", "SUPPORT_COGS",
        "PRODUCT_COGS", "SERVICES_COGS", "GROSS_PROFIT", "SM_OPEX", "RND_OPEX", "GA_OPEX", "TOTAL_OPEX", "DA",
        "NONGAAP_OP_INCOME", "SBC", "GAAP_OP_INCOME", "HEADCOUNT", "BILLINGS", "CAPACITY_BILLINGS",
        "BOOKINGS", "DEFERRED_REV", "RPO", "CRPO", "COLLECTIONS", "CAPEX", "FREE_CASH_FLOW", "ENDING_CASH",
        "DELTA_DEFERRED_REV", "NRR", "CUSTOMERS_1M", "G2000_CUSTOMERS", "CAPACITY_CUSTOMERS"]
SCENARIO_KEYS = ("optimization_pct", "price_change", "bc_mix_shift", "hosting_cost_change", "ai_ramp",
                 "top_customer_downsell")
BOUNDS = {"optimization_pct": (-0.5, 0.6), "price_change": (-0.3, 0.3), "bc_mix_shift": (0.0, 1.0),
          "hosting_cost_change": (-0.5, 0.5), "ai_ramp": (0.0, 4.0), "top_customer_downsell": (0.0, 1.0)}


def load_inputs(session, optimization_pct, price_change, bc_mix_shift, hosting_cost_change, ai_ramp, top_customer_downsell):
    drivers = {r["DRIVER_NAME"]: r["DRIVER_VALUE"]
               for r in session.table("FPA_LAB.PLAN.DRIVERS").select("DRIVER_NAME", "DRIVER_VALUE").collect()}
    opening = {r["ITEM"]: r["AMOUNT"]
               for r in session.table("FPA_LAB.PLAN.OPENING_BALANCES").select("ITEM", "AMOUNT").collect()}
    opening["customers"] = [{k.lower(): v for k, v in r.as_dict().items()}
                            for r in session.table("FPA_LAB.PLAN.OPENING_CUSTOMERS").collect()]
    vals = (optimization_pct, price_change, bc_mix_shift, hosting_cost_change, ai_ramp, top_customer_downsell)
    for k, v in zip(SCENARIO_KEYS, vals):
        if v is not None:
            drivers[k] = float(v)
        lo, hi = BOUNDS[k]   # guardrails on scenario inputs
        drivers[k] = min(max(float(drivers[k]), lo), hi)
    return drivers, opening
