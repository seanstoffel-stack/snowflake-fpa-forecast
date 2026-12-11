"""Generate synthetic finance-operations extracts (Workday Financials-style) for the ops modules (sql/20-24).

ALL DATA IS SYNTHETIC. Vendors use Microsoft-style sample names; people appear only as role codes.
Period: the January 2027 close (fiscal year end, FY2027). Deterministic (seed 2028).

Usage: python3 scripts/generate_ops_data.py   (writes ./data/ops, ~150 KB)
"""
from __future__ import annotations

import csv
import datetime as dt
import os
import random

HERE = os.path.dirname(__file__)
OUT = os.path.join(HERE, "..", "data", "ops")
rng = random.Random(2028)
D = dt.date


def write(name, header, rows):
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, name), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def bday(d, n):
    """n business days after d."""
    while n > 0:
        d += dt.timedelta(days=1)
        if d.weekday() < 5:
            n -= 1
    return d


# ---------------------------------------------------------------- vendors
VENDORS = [
    ("V-001", "Cloud Infrastructure Provider A", "HOSTING", "5000", "CORP", 30),
    ("V-002", "Cloud Infrastructure Provider B", "HOSTING", "5000", "CORP", 30),
    ("V-003", "GPU Inference Partner", "HOSTING", "5030", "CORP", 30),
    ("V-004", "Fabrikam Software", "SOFTWARE", "6100", "GA", 30),
    ("V-005", "Northwind Traders", "HARDWARE", "6100", "RND", 45),
    ("V-006", "Adventure Works Events", "MARKETING", "6200", "MARKETING", 30),
    ("V-007", "Tailspin Media", "MARKETING", "6200", "MARKETING", 30),
    ("V-008", "Proseware Consulting", "PROF_FEES", "6500", "GA", 30),
    ("V-009", "Lucerne Legal LLP", "PROF_FEES", "6500", "GA", 30),
    ("V-010", "Margie's Travel", "TRAVEL", "6300", "SALES", 15),
    ("V-011", "Alpine Office Space", "FACILITIES", "6400", "GA", 30),
    ("V-012", "Coho Workplace Supplies", "FACILITIES", "6400", "GA", 30),
    ("V-013", "Humongous Insurance", "INSURANCE", "6500", "GA", 30),
    ("V-014", "Trey Research", "SOFTWARE", "6700", "RND", 30),
    ("V-015", "Wide World Recruiting", "PROF_FEES", "6500", "GA", 30),
    ("V-016", "Consolidated Messenger", "FACILITIES", "6400", "GA", 15),
    ("V-017", "Wingtip Security Tools", "SOFTWARE", "6100", "RND", 30),
    ("V-018", "Graphic Design Studio", "MARKETING", "6200", "MARKETING", 30),
]
write("vendors.csv", ["VENDOR_ID", "VENDOR_NAME", "CATEGORY", "DEFAULT_ACCOUNT_ID", "DEFAULT_DEPT_ID", "PAYMENT_TERMS_DAYS"], VENDORS)
VMAP = {v[0]: v for v in VENDORS}

# ---------------------------------------------------------------- POs, receipts, invoices, P2P event log
pos, rcpts, invs, events = [], [], [], []
inv_no = 1000
ITEM = {"HOSTING": ("Committed compute capacity", 1, 60000, 140000), "SOFTWARE": ("Annual subscription seats", 20, 300, 1200),
        "HARDWARE": ("Developer laptops", 4, 2200, 3200), "MARKETING": ("Campaign services", 1, 8000, 40000),
        "PROF_FEES": ("Advisory hours", 40, 180, 450), "TRAVEL": ("Group travel booking", 1, 3000, 12000),
        "FACILITIES": ("Facilities services", 1, 4000, 22000), "INSURANCE": ("Policy premium", 1, 15000, 30000)}
seq = 0
for i in range(1, 61):
    v = VMAP[rng.choice([x[0] for x in VENDORS])]
    desc, qmax, plo, phi = ITEM[v[2]]
    qty = rng.randint(1, qmax) if qmax > 1 else 1
    price = round(rng.uniform(plo, phi), 2)
    req = D(2026, 11, 2) + dt.timedelta(days=rng.randint(0, 75))
    po_date = req + dt.timedelta(days=rng.randint(1, 4) + (6 if i % 9 == 0 else 0))   # approval bottleneck on some
    po = "PO-%04d" % i
    pos.append((po, v[0], po_date.isoformat(), v[4], v[3], desc, qty, price, round(qty * price, 2), "Requester (budget owner)", "Budget approver", "OPEN"))
    case_ev = [(req, "Create requisition", "Requester"), (req + dt.timedelta(days=1 + (5 if i % 9 == 0 else 0)), "Approve requisition", "Budget approver"),
               (po_date, "Create PO", "Procurement specialist")]
    # receipts: some POs not yet received at Jan 31 (GRNI / no-receipt exceptions)
    received = i % 11 != 0
    rqty = qty
    if i in (7, 19, 33, 46, 52):
        rqty = max(1, qty - rng.randint(1, max(1, qty // 3))) if qty > 1 else 1
    rdate = po_date + dt.timedelta(days=rng.randint(3, 14))
    if received:
        rcpts.append(("GR-%04d" % i, po, rdate.isoformat(), rqty, "Receiving clerk"))
        case_ev.append((rdate, "Receive goods", "Receiving clerk"))
    # invoices: most POs are invoiced; some received-not-invoiced at period end (accrual candidates)
    invoiced = not (received and i % 7 == 0 and rdate <= D(2027, 1, 31))
    if invoiced:
        inv_no += 1
        iqty = qty if i not in (7, 19, 33, 46, 52) else qty                # invoice billed full qty -> qty mismatch vs receipt
        iprice = price * (1.06 if i in (12, 27, 41, 58) else 1.0)          # price variance above 2% tolerance
        idate = (rdate if received else po_date) + dt.timedelta(days=rng.randint(1, 10))
        terms = v[5]
        inv = ("INV-%05d" % inv_no, v[0], "%s-%d" % (v[0][-3:], 7000 + inv_no), po, idate.isoformat(),
               (idate + dt.timedelta(days=terms)).isoformat(), iqty, round(iprice, 2), round(iqty * iprice, 2), "AP specialist")
        invs.append(inv)
        mdate = idate + dt.timedelta(days=rng.randint(0, 2))
        case_ev += [(idate, "Receive invoice", "AP specialist"), (mdate, "Three-way match", "System")]
        exc = (not received) or i in (7, 19, 33, 46, 52, 12, 27, 41, 58)
        if exc:
            case_ev.append((mdate + dt.timedelta(days=rng.randint(3, 9)), "Resolve match exception", "AP specialist"))
        appr = case_ev[-1][0] + dt.timedelta(days=rng.randint(1, 3))
        case_ev.append((appr, "Approve invoice", "AP manager"))
        pay = max(appr + dt.timedelta(days=1), D.fromisoformat(inv[5]) - dt.timedelta(days=rng.randint(0, 3)))
        if pay <= D(2027, 1, 31):
            case_ev.append((pay, "Pay invoice", "Treasury analyst"))
    for d_, a, r in case_ev:
        seq += 1
        events.append((po, a, d_.isoformat() + " %02d:%02d:00" % (rng.randint(8, 17), rng.randint(0, 59)), r))

# duplicate invoices (same vendor, same amount, near-identical invoice number) - 3 seeded
for src_i, mutate in ((3, lambda s: s.replace("-", "")), (15, lambda s: s + "A"), (29, lambda s: s)):
    s = invs[src_i]
    inv_no += 1
    d2 = (D.fromisoformat(s[4]) + dt.timedelta(days=rng.randint(2, 9))).isoformat()
    invs.append(("INV-%05d" % inv_no, s[1], mutate(s[2]), s[3], d2, s[5], s[6], s[7], s[8], "AP specialist"))
# non-PO invoices
for k in range(6):
    v = VMAP[rng.choice(["V-010", "V-012", "V-016", "V-009"])]
    inv_no += 1
    idate = D(2027, 1, rng.randint(3, 27))
    amt = round(rng.uniform(800, 9000), 2)
    invs.append(("INV-%05d" % inv_no, v[0], "%s-%d" % (v[0][-3:], 7000 + inv_no), "", idate.isoformat(),
                 (idate + dt.timedelta(days=v[5])).isoformat(), 1, amt, amt, "AP specialist"))
write("purchase_orders.csv", ["PO_ID", "VENDOR_ID", "PO_DATE", "DEPT_ID", "ACCOUNT_ID", "DESCRIPTION", "QTY", "UNIT_PRICE_USD", "AMOUNT_USD",
                              "REQUESTER_ROLE", "APPROVER_ROLE", "STATUS"], pos)
write("goods_receipts.csv", ["RECEIPT_ID", "PO_ID", "RECEIPT_DATE", "QTY_RECEIVED", "RECEIVED_BY_ROLE"], rcpts)
write("ap_invoices.csv", ["INVOICE_ID", "VENDOR_ID", "VENDOR_INVOICE_NO", "PO_ID", "INVOICE_DATE", "DUE_DATE", "QTY", "UNIT_PRICE_USD",
                          "AMOUNT_USD", "ENTERED_BY_ROLE"], invs)
write("p2p_event_log.csv", ["CASE_ID", "ACTIVITY", "EVENT_TS", "RESOURCE_ROLE"], events)

# synthetic invoice documents for AI_EXTRACT (text as an OCR step would return it)
docs = []
for s in invs[:6] + [invs[-7]]:
    v = VMAP[s[1]]
    po_line = ("PO reference: " + s[3]) if s[3] else "No PO reference"
    docs.append((s[0], "%s\nINVOICE  No. %s\nInvoice date: %s   Payment terms: Net %d\nBill to: Snowflake Jr. (Demo), Accounts Payable\n%s\n"
                 "Description: %s  Qty %s @ %.2f USD\nSubtotal %.2f USD  Tax 0.00  TOTAL DUE %.2f USD\nRemit by ACH. Questions: billing desk."
                 % (v[1], s[2], s[4], v[5], po_line, ITEM[v[2]][0], s[6], s[7], s[8], s[8])))
write("ap_invoice_documents.csv", ["INVOICE_ID", "DOCUMENT_TEXT"], docs)

# ---------------------------------------------------------------- AR invoices, payments (as of 2027-01-31)
cust = [r for r in csv.DictReader(open(os.path.join(HERE, "..", "data", "customers.csv")))
        if not r["CHURN_MONTH"]]
rng.shuffle(cust)
ar, pays = [], []
for k, c in enumerate(cust[:120]):
    tier = c["SIZE_TIER"]
    base = {"SMALL": 26000, "MID": 160000, "LARGE": 600000}[tier] if c["BILLING_MODEL"] == "CAPACITY" else {"SMALL": 2500, "MID": 9000, "LARGE": 30000}[tier]
    amt = round(base * rng.uniform(0.6, 1.4), 2)
    idate = D(2026, 8, 1) + dt.timedelta(days=rng.randint(0, 180))
    terms = 30 if c["BILLING_MODEL"] == "CAPACITY" else 15
    due = idate + dt.timedelta(days=terms)
    iid = "AR-%05d" % (k + 1)
    kind = "Annual capacity (in advance)" if c["BILLING_MODEL"] == "CAPACITY" else "On-demand usage (in arrears)"
    ar.append((iid, c["CUSTOMER_ID"], idate.isoformat(), due.isoformat(), amt, kind))
    r = rng.random()
    if due < D(2027, 1, 31) and r < 0.62:              # paid in full
        pdate = min(D(2027, 1, 31), due + dt.timedelta(days=rng.randint(-10, 20)))
        if pdate > idate:
            pays.append(("PMT-%05d" % (len(pays) + 1), iid, c["CUSTOMER_ID"], pdate.isoformat(), amt))
    elif r < 0.72:                                      # partial
        pdate = min(D(2027, 1, 31), idate + dt.timedelta(days=rng.randint(10, 60)))
        pays.append(("PMT-%05d" % (len(pays) + 1), iid, c["CUSTOMER_ID"], pdate.isoformat(), round(amt * 0.5, 2)))
write("ar_invoices.csv", ["AR_INVOICE_ID", "CUSTOMER_ID", "INVOICE_DATE", "DUE_DATE", "AMOUNT_USD", "BILLING_TYPE"], ar)
write("ar_payments.csv", ["PAYMENT_ID", "AR_INVOICE_ID", "CUSTOMER_ID", "PAYMENT_DATE", "AMOUNT_USD"], pays)

# ---------------------------------------------------------------- bank statement vs GL cash (January 2027)
bank, glc = [], []
n = 0


def add(date, amt, desc, ref, bank_side=True, gl_side=True, gl_amt=None, gl_shift=0):
    global n
    n += 1
    if bank_side:
        bank.append(("BNK-%04d" % n, date.isoformat(), amt, desc, ref))
    if gl_side:
        glc.append(("GLC-%04d" % n, (date - dt.timedelta(days=gl_shift)).isoformat(), gl_amt if gl_amt is not None else amt, desc, ref))


for p in pays:
    if p[3] >= "2027-01-01":
        add(D.fromisoformat(p[3]), p[4], "Customer receipt " + p[2], p[0], gl_shift=rng.choice([0, 0, 1]))
for s in invs:
    if "2027-01-01" <= s[5] <= "2027-01-31":
        add(D.fromisoformat(s[5]), -s[8], "ACH vendor payment " + s[1], s[0], gl_shift=rng.choice([0, 1, 2]))
for d_ in (D(2027, 1, 15), D(2027, 1, 29)):
    add(d_, -612000.00, "Payroll funding", "PAY-" + d_.strftime("%m%d"))
add(D(2027, 1, 31), 41250.18, "Interest credit", "INT-0131")
# seeded exceptions
add(D(2027, 1, 12), -45.00, "Bank service fee", "FEE-0112", gl_side=False)              # not booked in GL
add(D(2027, 1, 26), -125.00, "Wire fee", "FEE-0126", gl_side=False)
add(D(2027, 1, 30), -18342.50, "Check 10452 Lucerne Legal LLP", "CHK-10452", bank_side=False)   # outstanding check
add(D(2027, 1, 18), 12345.60, "Customer receipt CUST-0412", "PMT-X001", gl_amt=12354.60)  # transposition
add(D(2027, 1, 22), -9870.00, "ACH vendor payment V-016", "INV-DUPL", gl_side=True)
glc.append(("GLC-%04d" % (n + 1), "2027-01-22", -9870.00, "ACH vendor payment V-016 (posted twice)", "INV-DUPL"))  # duplicate GL post
add(D(2027, 1, 27), 7300.00, "Incoming wire - unidentified remitter", "WIRE-UNK", gl_side=False)
write("bank_statement_lines.csv", ["BANK_LINE_ID", "VALUE_DATE", "AMOUNT_USD", "DESCRIPTION", "REFERENCE"], bank)
write("gl_cash_lines.csv", ["GL_LINE_ID", "POSTING_DATE", "AMOUNT_USD", "DESCRIPTION", "REFERENCE"], glc)

# ---------------------------------------------------------------- GL journal entries (January 2027)
PREP = ["U-SA-01", "U-SA-02", "U-SA-03", "U-RA-01", "U-AP-01"]
APPR = ["U-AC-01", "U-CT-01"]
jl = []
for j in range(1, 71):
    src = rng.choice(["AP", "AR", "PAYROLL", "REVENUE", "MANUAL", "MANUAL", "ACCRUAL"])
    acct = {"AP": "6100", "AR": "4000", "PAYROLL": "6000", "REVENUE": "4000", "MANUAL": rng.choice(["6500", "6200", "6400"]), "ACCRUAL": "6500"}[src]
    amt = round(rng.lognormvariate(9.3, 1.0), 2)
    day = D(2027, 1, rng.randint(2, 31)) if src != "ACCRUAL" else D(2027, 2, rng.randint(1, 4))
    ts = dt.datetime(day.year, day.month, day.day, rng.randint(8, 18), rng.randint(0, 59))
    if ts.weekday() >= 5:
        ts = ts - dt.timedelta(days=ts.weekday() - 4)
    prep, appr = rng.choice(PREP), rng.choice(APPR)
    jl.append(["JE-%04d" % j, "2027-01-01", ts.isoformat(sep=" "), src, acct, "CORP" if acct.startswith("4") else "GA", amt, prep, appr,
               "%s entry" % src.title()])
# seeded anomalies
jl.append(["JE-0071", "2027-01-01", "2027-01-31 23:42:00", "MANUAL", "4000", "CORP", 250000.00, "U-SA-02", "U-AC-01", "Manual revenue adjustment"])  # late-night round manual revenue
jl.append(["JE-0072", "2027-01-01", "2027-01-24 10:15:00", "MANUAL", "6500", "GA", 48000.00, "U-SA-01", "U-SA-01", "Consulting true-up"])        # self-approved (SoD breach)
jl.append(["JE-0073", "2027-01-01", "2027-01-30 14:03:00", "MANUAL", "6200", "MARKETING", 120000.00, "U-SA-03", "U-CT-01", "Event accrual reclass"])  # Saturday post
jl.append(["JE-0074", "2027-01-01", "2027-01-24 10:19:00", "MANUAL", "6500", "GA", 48000.00, "U-SA-01", "U-AC-01", "Consulting true-up"])       # duplicate of 0072
write("gl_journal_entries.csv", ["JE_ID", "PERIOD", "POSTED_TS", "SOURCE", "ACCOUNT_ID", "DEPT_ID", "AMOUNT_USD", "PREPARED_BY", "APPROVED_BY", "DESCRIPTION"], jl)

# ---------------------------------------------------------------- intercompany (entities of the fictional group)
ic = []
for k, (a, b) in enumerate([("SFJR-US", "SFJR-UK"), ("SFJR-US", "SFJR-NL"), ("SFJR-UK", "SFJR-NL"), ("SFJR-US", "SFJR-AU")] * 3):
    amt = round(rng.uniform(20000, 180000), 2)
    other = amt
    if k == 4:
        other = round(amt * 0.985, 2)     # FX rate difference
    if k == 9:
        other = 0.0                       # counterparty not yet booked (timing)
    ic.append(("IC-%03d" % (k + 1), "2027-01-01", a, b, "Management fee recharge" if k % 2 == 0 else "Hosting cost recharge", amt, other))
write("intercompany.csv", ["IC_ID", "PERIOD", "FROM_ENTITY", "TO_ENTITY", "DESCRIPTION", "FROM_BOOKED_USD", "TO_BOOKED_USD"], ic)

# ---------------------------------------------------------------- close calendar (January 2027 close; as of BD+4 = 2027-02-05)
T = [  # (bd, workstream, task, owner_role, status)
    (-2, "Pre-close", "Lock purchasing cutoff and send accrual requests", "AP manager", "COMPLETE"),
    (-1, "Pre-close", "Confirm hosting usage statements received", "Senior accountant", "COMPLETE"),
    (1, "Cash", "Bank reconciliation - operating account", "Staff accountant", "COMPLETE"),
    (1, "Revenue", "Load consumption usage and price per credit", "Revenue accountant", "COMPLETE"),
    (1, "AP", "Three-way match exceptions cleared", "AP specialist", "COMPLETE"),
    (1, "Payroll", "Book payroll and benefits", "Staff accountant", "COMPLETE"),
    (2, "Revenue", "Consumption revenue and overage billing review", "Revenue accountant", "COMPLETE"),
    (2, "Accruals", "GRNI and services accruals", "Senior accountant", "COMPLETE"),
    (2, "AR", "Cash application and unapplied cash review", "AR / collections analyst", "COMPLETE"),
    (2, "Equity", "Stock-based compensation expense", "Senior accountant", "COMPLETE"),
    (3, "Revenue", "Deferred revenue roll-forward and RPO", "Revenue accountant", "COMPLETE"),
    (3, "Intercompany", "Intercompany recharges and matching", "Senior accountant", "COMPLETE"),
    (3, "Fixed assets", "Depreciation and capitalized software", "Staff accountant", "COMPLETE"),
    (3, "Accruals", "Hosting cost accrual true-up", "Senior accountant", "LATE"),
    (4, "Reconciliations", "Balance sheet reconciliations (cash, AR, AP, prepaid)", "Staff accountant", "IN_PROGRESS"),
    (4, "Revenue", "ASC 606 review: capacity drawdown and rollover", "Revenue accountant", "IN_PROGRESS"),
    (4, "Intercompany", "Intercompany eliminations", "Assistant controller", "IN_PROGRESS"),
    (5, "Review", "Flux review: P&L and balance sheet vs prior month", "Assistant controller", "NOT_STARTED"),
    (5, "Tax", "Income tax provision", "Tax manager", "NOT_STARTED"),
    (5, "Treasury", "Cash forecast update", "Treasury analyst", "NOT_STARTED"),
    (6, "Reporting", "GAAP to non-GAAP reconciliation", "FP&A manager", "NOT_STARTED"),
    (6, "Review", "Journal entry review and sign-off", "Controller", "NOT_STARTED"),
    (7, "Reporting", "Flash P&L and KPI pack to CFO", "FP&A manager", "NOT_STARTED"),
    (7, "SOX", "Control evidence pack for the quarter", "SOX / internal controls lead", "NOT_STARTED"),
    (8, "Close", "Lock period in the ERP", "Controller", "NOT_STARTED"),
]
start = D(2027, 1, 29)   # BD0 = last business day of January
close = []
for k, (bd, ws, task, owner, status) in enumerate(T, 1):
    due = bday(start, bd) if bd > 0 else start - dt.timedelta(days=-bd)
    done = ""
    if status == "COMPLETE":
        done = (due - dt.timedelta(days=rng.choice([0, 0, 1]))).isoformat()
    close.append(("CT-%02d" % k, "2027-01-01", bd, ws, task, owner, due.isoformat(), status, done,
                  "Y" if ws in ("Cash", "Revenue", "Reconciliations", "Review", "SOX", "Intercompany") else "N"))
write("close_tasks.csv", ["TASK_ID", "PERIOD", "BUSINESS_DAY", "WORKSTREAM", "TASK_NAME", "OWNER_ROLE", "DUE_DATE", "STATUS", "COMPLETED_DATE", "KEY_CONTROL"], close)
hist = [("2026-%02d-01" % m if m >= 2 else "2027-01-01", d) for m, d in zip(list(range(2, 13)), [10, 10, 9, 9, 9, 8, 8, 8, 7, 7, 7])]
write("close_history.csv", ["PERIOD", "DAYS_TO_CLOSE"], hist)

print("vendors", len(VENDORS), "pos", len(pos), "receipts", len(rcpts), "ap_invoices", len(invs), "events", len(events))
print("ar", len(ar), "payments", len(pays), "bank", len(bank), "glcash", len(glc), "je", len(jl), "ic", len(ic), "close", len(close), "docs", len(docs))
