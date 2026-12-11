"""Headcount planning data for Snowflake Jr. (synthetic). Reads data/employees.csv (unchanged) and the GL,
writes data/headcount/*.csv. People cost uses the same formula the GL generator used, so it reconciles:
    monthly cost = base salary x (1 + bonus target) x (1 + benefits load 22%) / 12 / 1.035^(calendar year - 2026)
SBC grants are sized so the roster's annual SBC run-rate (grant / 4) equals January 2027 GL SBC x 12 by department.
Open reqs (25, Feb 2027 - Jan 2028) match the base forecast's FY2028 ending headcount of 125."""
import csv, random, os, datetime as dt
from collections import defaultdict

ROOT = os.path.join(os.path.dirname(__file__), "..", "data")
rng = random.Random(2027)
emp = list(csv.DictReader(open(os.path.join(ROOT, "employees.csv"))))
gl = list(csv.DictReader(open(os.path.join(ROOT, "incoming", "gl_actuals_2027_01.csv"))))

LEVEL = {"Sales Development Rep": "P1", "Account Executive": "P3", "Sales Manager": "M1", "Solutions Engineer": "P3",
         "Product Marketing Manager": "P3", "Demand Gen Manager": "P3", "Developer Relations": "P3",
         "Software Engineer": "P2", "Senior Software Engineer": "P4", "Database Engineer": "P3", "Engineering Manager": "M2",
         "ML Engineer": "P3", "Accountant": "P2", "FP&A Analyst": "P2", "People Partner": "P3", "IT Administrator": "P2",
         "Controller": "M2", "Counsel": "P4", "Support Engineer": "P2", "Site Reliability Engineer": "P3",
         "Solutions Architect": "P4", "Implementation Consultant": "P2"}
LOC = {"AMER": ["San Mateo, CA", "Bozeman, MT", "Bellevue, WA", "New York, NY"],
       "EMEA": ["London, UK", "Berlin, DE", "Dublin, IE"], "APAC": ["Sydney, AU", "Singapore, SG", "Tokyo, JP"]}
FIRST = ["Alex", "Jordan", "Taylor", "Morgan", "Casey", "Riley", "Jamie", "Avery", "Quinn", "Drew", "Reese", "Rowan",
         "Sam", "Elliot", "Harper", "Kai", "Logan", "Parker", "Sage", "Skyler", "Emery", "Finley", "Hayden", "Lane"]
LAST = ["Abbott", "Barker", "Chen", "Dalton", "Ellis", "Fischer", "Garcia", "Hughes", "Iyer", "Jensen", "Kowalski",
        "Lindqvist", "Moreau", "Nakamura", "Okafor", "Patel", "Quinn", "Rossi", "Silva", "Tanaka", "Varga", "Weber"]
LVL_W = {"P1": 0.5, "P2": 0.8, "P3": 1.0, "P4": 1.4, "M1": 1.5, "M2": 1.9}

sbc_jan = defaultdict(float)
for r in gl:
    if r["ACCOUNT_ID"] == "6050":
        sbc_jan[r["DEPT_ID"]] += float(r["AMOUNT_USD"])
w = {e["EMPLOYEE_ID"]: float(e["BASE_SALARY_USD"]) * LVL_W[LEVEL[e["JOB_TITLE"]]] for e in emp}
wsum = defaultdict(float)
for e in emp:
    wsum[e["DEPT_ID"]] += w[e["EMPLOYEE_ID"]]

roster = []
for e in emp:
    loc = rng.choice(LOC[e["REGION"]])
    grant = 4 * 12 * sbc_jan[e["DEPT_ID"]] * w[e["EMPLOYEE_ID"]] / wsum[e["DEPT_ID"]]
    roster.append([e["EMPLOYEE_ID"], "%s %s" % (rng.choice(FIRST), rng.choice(LAST)), e["DEPT_ID"], e["JOB_TITLE"],
                   LEVEL[e["JOB_TITLE"]], loc, e["REGION"], e["HIRE_DATE"], e["BASE_SALARY_USD"], e["BONUS_TARGET_PCT"],
                   0.22, round(grant, 2), 4, "ACTIVE"])

# open reqs: FY2028 growth by department (base forecast: 100 -> 125)
REQS = {"SALES": 6, "MARKETING": 2, "RND": 9, "GA": 4, "SUPPORT": 3, "PROSERV": 1}
TITLES = {"SALES": ["Account Executive", "Solutions Engineer", "Sales Development Rep"], "MARKETING": ["Product Marketing Manager", "Demand Gen Manager"],
          "RND": ["Senior Software Engineer", "Database Engineer", "ML Engineer", "Software Engineer"], "GA": ["Accountant", "FP&A Analyst", "People Partner", "IT Administrator"],
          "SUPPORT": ["Support Engineer", "Site Reliability Engineer"], "PROSERV": ["Solutions Architect"]}
BASE = {"SALES": 140000, "MARKETING": 130000, "RND": 180000, "GA": 125000, "SUPPORT": 115000, "PROSERV": 130000}
months = [dt.date(2027 + (1 + i) // 12, (1 + i) % 12 + 1, 1) for i in range(12)]   # Feb 2027 .. Jan 2028
reqs, n = [], 0
for dept, k in REQS.items():
    for j in range(k):
        n += 1
        title = TITLES[dept][j % len(TITLES[dept])]
        start = months[min(11, int((j + 0.5) * 12 / k))]
        region = rng.choice(["AMER", "AMER", "AMER", "EMEA", "APAC"])
        status = "OFFER_ACCEPTED" if start <= dt.date(2027, 3, 1) else ("INTERVIEWING" if start <= dt.date(2027, 6, 1) else "APPROVED")
        sal = round(BASE[dept] * rng.uniform(0.9, 1.2), -3)
        reqs.append(["REQ-%03d" % n, dept, title, LEVEL[title], rng.choice(LOC[region]), region, "NEW", status,
                     start.isoformat(), sal, 0.5 if dept == "SALES" else 0.10, 0.22,
                     round(sal * LVL_W[LEVEL[title]] * 1.6, -3), "Hiring manager %s" % dept.title()])

# FY2027 hiring plan (budget, set Jan 2026): actual hires plus 3 earlier R&D hires that did not happen
plan = defaultdict(int)
for e in emp:
    d = dt.date.fromisoformat(e["HIRE_DATE"]).replace(day=1)
    if dt.date(2026, 2, 1) <= d <= dt.date(2027, 1, 1):
        plan[(d.isoformat(), e["DEPT_ID"])] += 1
for m in ("2026-04-01", "2026-07-01", "2026-10-01"):
    plan[(m, "RND")] += 1
for r in reqs:
    plan[(r[8], r[1])] += 1
ATTR = {"SALES": 0.18, "MARKETING": 0.12, "RND": 0.09, "GA": 0.10, "SUPPORT": 0.14, "PROSERV": 0.12}

def write(name, hdr, rows):
    with open(os.path.join(ROOT, "headcount", name), "w", newline="") as fh:
        wr = csv.writer(fh); wr.writerow(hdr); wr.writerows(rows)

write("hc_roster.csv", ["EMPLOYEE_ID", "EMPLOYEE_NAME", "DEPT_ID", "JOB_TITLE", "JOB_LEVEL", "LOCATION", "REGION", "START_DATE",
                        "BASE_SALARY_USD", "BONUS_TARGET_PCT", "BENEFITS_LOAD_PCT", "SBC_GRANT_USD", "SBC_VEST_YEARS", "STATUS"], roster)
write("hc_open_reqs.csv", ["REQ_ID", "DEPT_ID", "JOB_TITLE", "JOB_LEVEL", "LOCATION", "REGION", "REQ_TYPE", "STATUS",
                           "PLANNED_START_MONTH", "BASE_SALARY_USD", "BONUS_TARGET_PCT", "BENEFITS_LOAD_PCT", "SBC_GRANT_USD", "HIRING_MANAGER"], reqs)
write("hc_hiring_plan.csv", ["PERIOD", "DEPT_ID", "PLANNED_HIRES"], sorted((k[0], k[1], v) for k, v in plan.items()))
write("hc_attrition_assumptions.csv", ["DEPT_ID", "ANNUAL_ATTRITION_PCT"], sorted(ATTR.items()))
print(len(roster), len(reqs), sum(plan.values()))
