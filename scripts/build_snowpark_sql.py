"""Regenerate sql/06_snowpark_forecast.sql so the procedures embed exactly the model code in
snowpark/fpa_model.py (single source of truth, unit-tested locally) plus the input loader.
Usage: python3 scripts/build_snowpark_sql.py"""
import os
import sys
import textwrap

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, "..", "snowpark"))
import fpa_model as fm  # noqa: E402

model = open(os.path.join(HERE, "..", "snowpark", "fpa_model.py")).read()
loader = open(os.path.join(HERE, "..", "snowpark", "scenario_loader.py")).read()
loader = loader.split('"""', 2)[2].lstrip("\n")
assert "$$" not in model and "$$" not in loader
template = open(os.path.join(HERE, "..", "snowpark", "06_template.sql")).read()
cols = "period DATE, fiscal_year INT, fiscal_quarter INT, " + ", ".join(
    c.lower() + " FLOAT" for c in fm.OUTPUT_COLUMNS[3:])
returns = "\n    ".join(textwrap.wrap(cols, 110))
out = template.replace("#__FPA_MODEL__", model).replace("#__LOADER__", loader).replace("#__RETURNS__", returns)
open(os.path.join(HERE, "..", "sql", "06_snowpark_forecast.sql"), "w").write(out)
print("wrote sql/06_snowpark_forecast.sql")
