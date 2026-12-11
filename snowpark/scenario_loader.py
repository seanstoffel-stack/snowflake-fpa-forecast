"""Snowflake-side input loader embedded into sql/06 by scripts/build_snowpark_sql.py (uses names from fpa_model)."""
COLS = OUTPUT_COLUMNS   # defined in fpa_model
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
