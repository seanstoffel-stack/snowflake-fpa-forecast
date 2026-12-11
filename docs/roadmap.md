# Finance Applications roadmap (demo): Snowflake Jr. Office of the CFO

Author: Sean Stoffel. Written as a product owner would for the fictional Snowflake Jr. (Demo); all data in this repo is synthetic.

## Product vision
The ERP stays the system of record for the ledger, AP and AR. Snowflake is the governed data and agent layer: agents read finance
data in Snowflake, propose work (matches, entries, emails, explanations), and people approve under their own permissions. Every AI
action is explainable, logged and tested like any other SOX control.

## Users and their problems
| User | Pain today | What we ship |
|---|---|---|
| Staff accountant | Bank reconciliation is manual matching plus spreadsheet notes | Rule-based auto-match, AI-triaged exceptions queue (`OPS.RECON_EXCEPTIONS`) |
| Assistant controller | Flux and JE review happen at the end of close, under time pressure | Rule flags + AI review notes on risky JEs (`OPS.JE_REVIEW`), flux view |
| Controller | Accrual entries arrive late and unexplained; SoD is enforced by habit | Agent-drafted GRNI accruals in `OPS.JE_PROPOSED`, approval procedure with SoD checks |
| AP manager | Match exceptions and duplicate invoices are found after payment | Three-way match and duplicate checks before payment, AI invoice capture tie-out |
| AR / collections analyst | Worklist is sorted by amount, not by risk | Priority score and AI dunning drafts (never sent automatically) |
| Revenue accountant | Capacity drawdown and renewal risk live in spreadsheets | Capacity drawdown view with expected unused capacity and overage |
| SOX lead / auditor | Evidence collection is screenshots and emails | Controls matrix with automated tests, access-review snapshots, Git change log, agent audit log |

## KPIs (defined in SQL so they are reproducible)
| KPI | Source | Demo value |
|---|---|---|
| Days to close | `OPS.V_CLOSE_KPIS` | Plan 8 days vs 10 a year ago |
| Bank auto-match rate | `OPS.V_RECON_SUMMARY` | 43 of 49 items (88%) |
| AP first-pass match rate | `OPS.V_AP_THREE_WAY_MATCH` | 45 of 61 invoices |
| Touchless P2P rate, requisition-to-pay days | `OPS.V_P2P_KPIS` | computed live |
| AI accuracy vs answer key | `OPS.EVAL_RECON_KEY` | checked in `sql/24` |
| Control effectiveness | `CTRL.V_CONTROL_STATUS` | 9 of 14 automated controls pass; 5 fail on seeded exceptions |

## Prioritization (value x effort)
| # | Capability | Value | Effort | Why this order |
|---|---|---|---|---|
| 1 | Collections prioritization + dunning drafts | High (cash) | Low | Read-only data, drafts only, fast payback |
| 2 | Bank reconciliation auto-match + AI triage | High (close days) | Low | Deterministic rules first; AI only explains |
| 3 | JE anomaly and flux review | High (audit risk) | Medium | Needs agreed rules with the controller |
| 4 | AP three-way match + duplicate block | High (leakage) | Medium | Depends on clean receipt data from procurement |
| 5 | Agent-drafted accruals with approval | Medium | Medium | Needs SoD roles and an approval UI |
| 6 | Controls automation and evidence | High (SOX cost) | Medium | Reuses the same queries as the modules |
| 7 | Process mining on P2P / O2C | Medium | Low | Points the next agents at the real bottlenecks |
| 8 | Posting approved entries back to the ERP | High | High | Last: only after shadow mode proves accuracy |

## Staged rollout
1. **Shadow mode.** Agents run beside the team for one or two closes; outputs are compared to what people did. Nothing is written back.
2. **Assist.** Suggestions appear in the worklists; a person accepts each one. Accuracy and override rates are tracked per agent.
3. **Approve-to-act.** Agents draft entries and emails into PROPOSED / DRAFT tables; a person with the right role approves.
4. **Scaled automation.** Only for rules with a proven record (for example, exact bank matches), with sampling-based review and
   the controls in `CTRL.CONTROLS` running every day.

## Controls by design
* Separation of duties by grants: preparer and approver roles each get only their own procedure and no table writes; the approving login can never be the preparing login. The procedures cannot read the caller's role (owner's rights), so the grant is the role check; see the design note in `sql/23`.
* Agents and the app are read-only; writes go only to PROPOSED / DRAFT tables through owner's-rights procedures that check the caller's role.
* Numbers come from SQL; models write words. Every model output carries the model name and timestamp and starts as pending review.
* Every agent action and every approval attempt, including blocked ones, is logged (`CTRL.AGENT_AUDIT_LOG`, `CTRL.APPROVAL_LOG`).
* Change management: code deploys from the Git main branch; the change log is exported from Git history (`scripts/export_change_log.py`).

## What a real rollout would add (not built here)
Workday Financials connectors and write-back APIs, SSO-mapped user identities for SoD, a second-person code review rule on the
repository, a ticket reference on every change, and Snowflake Intelligence as the front door for finance users.
