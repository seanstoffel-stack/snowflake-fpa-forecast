"""Regenerate sql/06_snowpark_forecast.sql so the procedures embed exactly the model code in
snowpark/fpa_model.py (single source of truth, unit-tested locally) plus the input loader.
Usage: python3 scripts/build_snowpark_sql.py"""
import os

HERE = os.path.dirname(__file__)
model = open(os.path.join(HERE, "..", "snowpark", "fpa_model.py")).read()
loader = open(os.path.join(HERE, "..", "snowpark", "scenario_loader.py")).read()
loader = loader.split('"""', 2)[2].lstrip("\n")
assert "$$" not in model and "$$" not in loader
template = open(os.path.join(HERE, "..", "snowpark", "06_template.sql")).read()
out = template.replace("#__FPA_MODEL__", model).replace("#__LOADER__", loader)
open(os.path.join(HERE, "..", "sql", "06_snowpark_forecast.sql"), "w").write(out)
print("wrote sql/06_snowpark_forecast.sql")
