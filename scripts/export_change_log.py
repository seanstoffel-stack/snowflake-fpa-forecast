"""Export git history to data/ops/change_log.csv (change-management evidence for CTRL.CHANGE_LOG).

Only the public noreply author name, commit hash, date, subject and file counts are exported.
Usage: python3 scripts/export_change_log.py   (run before committing; the newest commit is the one before the export)
"""
import csv
import os
import subprocess

ROOT = os.path.join(os.path.dirname(__file__), "..")
PROD = ("sql/", "streamlit/", "snowpark/")
out = subprocess.run(["git", "log", "--pretty=format:%x1e%H%x1f%aI%x1f%an%x1f%s", "--name-only"], cwd=ROOT,
                     capture_output=True, text=True, check=True).stdout
rows = []
for rec in out.split("\x1e"):
    if not rec.strip():
        continue
    head, *files = rec.strip("\n").split("\n")
    h, date, author, subject = head.split("\x1f")
    files = [f for f in files if f]
    rows.append((h, date, author, subject.replace("\n", " ")[:200], len(files), any(f.startswith(PROD) for f in files)))
with open(os.path.join(ROOT, "data", "ops", "change_log.csv"), "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["COMMIT_HASH", "COMMITTED_AT", "AUTHOR", "SUBJECT", "FILES_CHANGED", "TOUCHES_PRODUCTION"])
    w.writerows(rows)
print(len(rows), "commits exported")
