"""Synthetic documents for Cortex Search and AI_EXTRACT. ALL FICTIONAL ("Snowflake Jr. (Demo)").
Written in the style of public descriptions of consumption pricing; not copied from any company."""
import csv, os

ROOT = os.path.join(os.path.dirname(__file__), "..", "data", "docs")

DOCS = [
 ("PRC-001", "PRICING_POLICY", "2026-01-01", "Price per credit by edition, cloud and region",
  "Snowflake Jr. (Demo) lists compute at 2.00 USD per credit for Standard, 3.00 for Enterprise and 4.00 for Business Critical in US regions on every cloud. EU regions carry a 30 percent uplift and APAC regions 25 percent. Storage lists at 23 USD per terabyte per month on compressed data. Data transfer is billed per terabyte by source cloud and destination region. On-demand usage is billed monthly in arrears at list price."),
 ("PRC-002", "PRICING_POLICY", "2026-01-01", "Capacity discount authority",
  "Capacity customers receive a platform-credit discount on list price set in the order form. Account executives may approve up to 15 percent. 15 to 25 percent requires the VP Sales. Above 25 percent requires the CFO and a commitment of at least 1,000,000 USD per year. The discount does not apply to AI services credits. Price changes take effect at renewal; existing capacity contracts keep their price for the term."),
 ("PRC-003", "PRICING_POLICY", "2026-09-01", "AI services pricing",
  "AI services (model inference, document extraction and agents) consume AI credits priced separately from platform credits. AI credits draw down the same prepaid capacity balance. Customers in the AI early-adopter program receive a 20 percent AI credit discount for the first 12 months. Finance tracks AI revenue as a share of compute revenue; the FY2028 plan assumes 8 percent within 24 months."),
 ("CAP-001", "CONTRACT_TERMS", "2026-01-01", "Standard capacity contract terms",
  "Capacity contracts run one to four years and are invoiced annually in advance, net 30. Purchased capacity is drawn down as credits, storage and transfer are consumed at the contracted prices. Consumption above the prepaid balance is billed monthly in arrears at the contracted rate unless the customer amends to buy more capacity. Unused capacity at the end of the term may roll over to the next contract only if the customer renews with an equal or larger commitment within 30 days."),
 ("CAP-002", "CONTRACT_TERMS", "2026-01-01", "Revenue recognition and RPO for capacity",
  "Product revenue is recognized as capacity is consumed, not ratably. Invoiced but unconsumed capacity is deferred revenue. Remaining performance obligations equal deferred revenue plus non-cancelable contracted amounts not yet invoiced; on-demand usage is excluded. Current RPO is the portion expected to be consumed in the next 12 months based on each customer's consumption pattern."),
 ("CAP-003", "CONTRACT_TERMS", "2026-03-01", "Early renewal and amendment policy",
  "When a customer is on track to exhaust its prepaid capacity more than 60 days before term end, the account team proposes an amendment or early renewal. Early renewals restart the term and roll forward any unused balance. Sales commission is paid on the annualized increase in committed capacity, not on consumption."),
 ("CON-OPT-001", "CONSUMPTION_NOTE", "2026-05-15", "Consumption optimization playbook",
  "Customers commonly reduce credits through warehouse right-sizing, auto-suspend, query tuning and moving workloads to cheaper storage tiers. Typical optimization programs cut compute credits 10 to 25 percent within one quarter. FP&A models optimization as a step-down in compute credits phased over three months; storage is usually unaffected. Optimizations often precede new workload growth within two to three quarters."),
 ("CON-OPT-002", "CONSUMPTION_NOTE", "2026-07-20", "Large customer optimization, July 2026",
  "Our largest capacity customer completed a cost optimization program in July 2026 that reduced its compute consumption about 25 percent. The customer kept its annual commitment. The change explains most of the product revenue shortfall against the FY2027 budget in the second half of the year."),
 ("CON-OPT-003", "CONSUMPTION_NOTE", "2026-03-10", "Hyperscaler cost notice: Azure regions",
  "Our Azure hosting agreement reprices from April 1, 2026, raising compute and storage costs about 8 percent in Azure regions. AWS and GCP costs are unchanged. The FY2027 budget assumed no change. Engineering efficiency work (better packing of compute) targets a 5 percent reduction in cost per credit across clouds during FY2028."),
 ("FPA-001", "FPA_POLICY", "2026-01-01", "Reforecast and plan snapshots",
  "The plan is reforecast monthly after close. Before any driver change FP&A snapshots the driver table and plan outputs (zero-copy clone). Variances above 2.5 percent and 100,000 USD on any P&L line need written commentary reviewed by the CFO. AI-drafted commentary must be reviewed by a person before it is shared. Non-GAAP operating income excludes stock-based compensation."),
 ("FPA-002", "FPA_POLICY", "2026-01-01", "Key metric definitions",
  "Net revenue retention: product revenue in the latest 12 months from customers with capacity contracts who were active at the start of the prior 12 months, divided by their product revenue in the prior 12 months; churned customers count as zero. Customers over 1 million: capacity customers with trailing 12-month product revenue above 1,000,000 USD. Free cash flow: operating cash flow less capital expenditures."),
 ("FPA-003", "FPA_POLICY", "2026-02-01", "GAAP and non-GAAP reporting",
  "Snowflake Jr. reports on a GAAP basis and a non-GAAP basis in the format Snowflake uses in its earnings releases. Non-GAAP results exclude stock-based compensation-related charges (stock compensation plus employer payroll tax on equity), amortization of acquired intangibles, expenses or benefits associated with acquisitions and strategic investments, restructuring, and asset impairment related to office facility exits. The reconciliation starts from the GAAP measure, lists each adjustment, and ends at the non-GAAP measure for product gross profit, operating income, net income and free cash flow. Adjusted free cash flow adds back employer payroll tax on employee stock transactions."),
 ("ACQ-001", "FPA_POLICY", "2025-02-15", "Acquisition of Litware AI Labs (fictional)",
  "In February 2025 Snowflake Jr. acquired Litware AI Labs (fictional), a small AI startup, for cash. Acquired intangibles of 5.6 million USD are amortized over five years: acquired technology in cost of product revenue (60,000 USD a month) and customer relationships in sales and marketing and R&D (33,000 USD a month). One-time deal costs of 620,000 USD were expensed in February 2025 and are excluded from non-GAAP results. In August 2025 a small restructuring cost 460,000 USD and an office exit impaired 150,000 USD; both are excluded from non-GAAP results."),
 ("FIN-003", "FPA_POLICY", "2026-01-01", "Data access",
  "Individual compensation is restricted to the People team and the CFO. Budget owners see compensation for their region in bands only. Plan and actuals at department level are open to finance users. AI agents may read governed views only and may never change data."),
]

ORDER_FORMS = [
 ("OF-0001", "Contoso Pharmaceuticals (fictional)", "Order form: Contoso Pharmaceuticals (fictional) purchases 3,600,000 USD of capacity over 36 months starting 2026-03-01, invoiced 1,200,000 USD annually in advance. Edition: Business Critical on AWS US West. Platform credit discount 22 percent. Unused capacity rolls over on renewal of equal or greater commitment. Usage above capacity billed monthly in arrears at the contracted rate."),
 ("OF-0002", "Northwind Traders (fictional)", "Renewal order: Northwind Traders (fictional), Enterprise edition on Azure West Europe, 12-month term from 2026-07-01, capacity 420,000 USD invoiced in advance. No rollover of unused capacity. Overage billed in arrears at list price less 10 percent."),
 ("OF-0003", "Adventure Works Cycles (fictional)", "Order form: Adventure Works Cycles (fictional), Standard edition on GCP US Central, 24 months from 2026-09-15, total capacity 150,000 USD billed 75,000 USD per year in advance; rollover allowed; overage at contracted rate."),
 ("OF-0004", "Tailspin Toys (fictional)", "Amendment: Tailspin Toys (fictional) adds 250,000 USD of capacity effective 2026-10-01 to its Enterprise edition contract on AWS US East, co-terminus with the existing term ending 2027-09-30; rollover terms unchanged (allowed)."),
 ("OF-0005", "Woodgrove Bank (fictional)", "Order form: Woodgrove Bank (fictional), Business Critical edition on Azure East US 2, 48 months from 2027-01-01, annual commitment 2,000,000 USD invoiced annually in advance, platform credit discount 28 percent approved by the CFO. Includes 100,000 USD of AI services credits. Rollover allowed."),
 ("OF-0006", "Proseware Inc. (fictional)", "Notice of non-renewal: Proseware Inc. (fictional) will move to on-demand usage when its 12-month Standard edition capacity contract (90,000 USD) ends on 2026-12-31. Unused capacity of 12,400 USD will not roll over."),
]


def write_all():
    os.makedirs(ROOT, exist_ok=True)
    with open(os.path.join(ROOT, "fpa_documents.csv"), "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n", quoting=csv.QUOTE_ALL)
        w.writerow(["DOC_ID", "DOC_TYPE", "PUBLISHED_DATE", "TITLE", "BODY"])
        w.writerows(DOCS)
    with open(os.path.join(ROOT, "order_forms.csv"), "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n", quoting=csv.QUOTE_ALL)
        w.writerow(["CONTRACT_ID", "COUNTERPARTY", "CONTRACT_TEXT"])
        w.writerows(ORDER_FORMS)


if __name__ == "__main__":
    write_all()
