"""Synthetic documents for Cortex Search / AI_CLASSIFY / AI_EXTRACT. ALL FICTIONAL.
Notices are invented for this demo; they are not real government notices. HTS-style codes
are illustrative only. Run via scripts/generate_data.py (imported) or directly."""
import csv, os

ROOT = os.path.join(os.path.dirname(__file__), "..", "data", "docs")

TARIFF_NOTICES = [
 ("TN-2025-014", "2025-03-01", "Fictional notice: duty increase on edge computing units",
  "SYNTHETIC DEMO NOTICE. Effective April 1, 2025 the additional ad valorem duty on edge computing units classified under illustrative code 8471.50 imported from Lane A origin rises from 7.5 percent to 25 percent of customs value (FOB plus freight). Goods in transit before the effective date are exempt if entered within 30 days."),
 ("TN-2026-031", "2026-06-02", "Fictional notice: second duty increase on edge computing units and sensor modules",
  "SYNTHETIC DEMO NOTICE. Effective July 1, 2026 the additional duty on illustrative codes 8471.50 (edge computing units) and 9031.80 (measuring and test sensor modules) from Lane A origin increases from 25 percent to 35 percent. No product exclusions are granted. Importers should expect the rate to remain through at least December 2027."),
 ("TN-2026-044", "2026-09-15", "Fictional notice: exclusion process opened for test instruments",
  "SYNTHETIC DEMO NOTICE. A 60-day exclusion request window opens for illustrative code 9031.80 test instruments used in laboratory validation. Exclusions, if granted, apply retroactively to entries after July 1, 2026 and expire twelve months after grant. Applicants must show no alternate source outside Lane A origin."),
 ("TN-2026-052", "2026-10-20", "Fictional notice: Lane B origin remains duty free",
  "SYNTHETIC DEMO NOTICE. Goods substantially transformed in Lane B origin remain eligible for 0 percent additional duty under the bilateral agreement. Final assembly alone does not qualify; at least 40 percent regional value content is required. Certificates of origin must be retained for five years."),
 ("TN-2026-058", "2026-11-05", "Fictional notice: de minimis threshold change",
  "SYNTHETIC DEMO NOTICE. The de minimis threshold for low-value shipments is withdrawn for all Lane A origin goods. Spare parts shipped directly to customers will be subject to standard entry and the 35 percent additional duty. This affects warranty replacement parts."),
 ("TN-2026-061", "2026-11-28", "Fictional notice: software and cloud services not covered",
  "SYNTHETIC DEMO NOTICE. Electronically delivered software, cloud compute subscriptions and remote implementation services are not goods and are outside the scope of the additional duties. Bundled hardware and software sold under one price must allocate customs value to the hardware component."),
]

POLICIES = [
 ("POL-PRC-001", "2026-01-01", "Pricing policy: subscription list prices and discount authority",
  "Fabrikam Simulation (fictional) list annual contract values are SMB 27,000, Mid-market 79,000 and Enterprise 203,000 USD for FY2027. Account executives may discount up to 10 percent. 10 to 20 percent needs the VP Sales. Above 20 percent needs the CFO and must include a multi-year commitment. Price increases on renewals are capped at 7 percent per year."),
 ("POL-PRC-002", "2026-01-01", "Pricing policy: overage and commit",
  "Customers commit to annual core-hour volumes at 0.40 USD per core-hour. Usage above commit is billed monthly in arrears at 1.25 times the commit rate. Unused commit does not roll over. Finance reviews accounts above 120 percent utilization quarterly for an upsell to a higher commit."),
 ("POL-PRC-003", "2026-07-15", "Pricing policy: tariff surcharge on hardware",
  "When the additional duty on Lane A hardware exceeds the rate assumed in the supply contract (25 percent), Sales may add a published tariff surcharge to new hardware quotes equal to the incremental duty per unit, rounded up to the nearest 50 USD. Surcharges are not applied to software, cloud compute or services, and are removed if the duty falls."),
 ("POL-FPA-001", "2026-01-01", "FP&A policy: reforecast and plan snapshots",
  "The operating plan is reforecast monthly after close. Before any driver change, FP&A snapshots the driver table and plan outputs (zero-copy clone) with the version name and date. Variances above 2.5 percent and 100,000 USD on any P&L line require written commentary reviewed by the CFO. AI-drafted commentary must be reviewed by a person before it is shared."),
 ("POL-FPA-002", "2026-01-01", "FP&A policy: sourcing lane decisions",
  "Moving hardware production from Lane A to Lane B requires a business case showing the breakeven tariff including one-time setup cost, the extra working capital from the longer lead time, and the gross margin impact over 24 months. The decision needs CFO and COO approval."),
 ("POL-FIN-003", "2026-01-01", "Finance policy: data access",
  "Individual compensation is restricted to the People team and the CFO. Budget owners see compensation for their region in bands only. Plan and actuals at department level are open to all finance users. AI agents may read governed views only and may never change data."),
]

CONTRACTS = [
 ("CTR-0001", "Contoso Aerospace (fictional)", "Order form: Contoso Aerospace (fictional) subscribes to the Enterprise simulation plan for 36 months starting 2026-03-01 at an annual contract value of 214,000 USD, with a 5 percent annual price escalator. Commit 535,000 core-hours per year; overage at 1.25x. Includes two edge appliances at 21,600 USD each."),
 ("CTR-0002", "Northwind Traders (fictional)", "Renewal: Northwind Traders (fictional), Mid-market plan, 12 months from 2026-07-01, ACV 81,500 USD, no escalator. Customer may terminate for convenience with 90 days notice after month 6."),
 ("CTR-0003", "Adventure Works Cycles (fictional)", "Order form: Adventure Works Cycles (fictional), SMB plan, 24 months from 2026-09-15, annual fee 26,400 USD, 3 percent escalator in year 2, 40 sensor validation kits at 2,160 USD each delivered in Q4 2026."),
 ("CTR-0004", "Tailspin Toys (fictional)", "Amendment: Tailspin Toys (fictional) increases its Mid-market commit by 30 percent effective 2026-10-01; new ACV 102,700 USD for the remaining 15 months of the term. Hardware tariff surcharge of 300 USD per sensor kit accepted."),
 ("CTR-0005", "Litware Inc. (fictional)", "Order form: Litware Inc. (fictional), Enterprise plan, 12 months from 2026-12-01, ACV 189,000 USD with a 15 percent discount approved by the CFO, implementation fee 37,800 USD over 3 months."),
 ("CTR-0006", "Proseware Inc. (fictional)", "Notice of non-renewal: Proseware Inc. (fictional) will not renew its SMB plan ending 2026-12-31, ACV 23,900 USD, citing budget cuts. Outstanding overage of 4,120 USD remains payable."),
]


def write_all():
    os.makedirs(ROOT, exist_ok=True)
    with open(os.path.join(ROOT, "fpa_documents.csv"), "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n", quoting=csv.QUOTE_ALL)
        w.writerow(["DOC_ID", "DOC_TYPE", "PUBLISHED_DATE", "TITLE", "BODY"])
        for d, dt_, t, b in TARIFF_NOTICES:
            w.writerow([d, "TARIFF_NOTICE", dt_, t, b])
        for d, dt_, t, b in POLICIES:
            w.writerow([d, "POLICY", dt_, t, b])
    with open(os.path.join(ROOT, "contracts.csv"), "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n", quoting=csv.QUOTE_ALL)
        w.writerow(["CONTRACT_ID", "COUNTERPARTY", "CONTRACT_TEXT"])
        w.writerows(CONTRACTS)


if __name__ == "__main__":
    write_all()
