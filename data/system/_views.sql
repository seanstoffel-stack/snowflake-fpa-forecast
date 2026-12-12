
CREATE OR REPLACE VIEW FPA_LAB.FIN.V_PLAN_ROLLUP AS
SELECT version_id, period, account_id, dept_id, COUNT(*) AS line_items, SUM(amount_usd) AS amount_usd
FROM FPA_LAB.FIN.PLAN_LINE_ITEMS GROUP BY version_id, period, account_id, dept_id;

CREATE OR REPLACE VIEW FPA_LAB.ADM.V_USER_PERMISSIONS AS
SELECT u.user_id, MAX(IFF(r.can_plan, 1, 0)) AS can_plan, MAX(IFF(r.can_prepare_je, 1, 0)) AS can_prepare_je, MAX(IFF(r.can_approve_je, 1, 0)) AS can_approve_je,
       MAX(IFF(r.can_lock_version, 1, 0)) AS can_lock_version, MAX(IFF(r.can_admin_users, 1, 0)) AS can_admin_users
FROM FPA_LAB.ADM.USER_ROLES u JOIN FPA_LAB.ADM.APP_ROLES r ON r.app_role = u.app_role GROUP BY u.user_id;

CREATE OR REPLACE VIEW FPA_LAB.ADM.V_SOD_CONFLICTS AS
SELECT p.user_id, s.rule_id, s.risk, s.description
FROM FPA_LAB.ADM.V_USER_PERMISSIONS p CROSS JOIN FPA_LAB.ADM.SOD_RULES s
WHERE (CASE s.permission_a WHEN 'CAN_PREPARE_JE' THEN p.can_prepare_je WHEN 'CAN_ADMIN_USERS' THEN p.can_admin_users WHEN 'CAN_PLAN' THEN p.can_plan ELSE 0 END) = 1
  AND (CASE s.permission_b WHEN 'CAN_APPROVE_JE' THEN p.can_approve_je WHEN 'CAN_LOCK_VERSION' THEN p.can_lock_version ELSE 0 END) = 1;

CREATE OR REPLACE VIEW FPA_LAB.ADM.V_EDIT_PERMISSION AS
SELECT v.version_id, v.status, u.user_id,
       IFF(v.status = 'OPEN' AND p.can_plan = 1, TRUE, FALSE) AS can_edit,
       CASE WHEN v.status <> 'OPEN' THEN 'Version locked' WHEN p.can_plan = 1 THEN 'Allowed' ELSE 'No planning permission' END AS reason
FROM FPA_LAB.ADM.VERSIONS v CROSS JOIN FPA_LAB.ADM.V_USER_PERMISSIONS p JOIN FPA_LAB.ADM.APP_USERS u ON u.user_id = p.user_id;

CREATE OR REPLACE VIEW FPA_LAB.ACCT.V_JE_LINES AS
SELECT d.je_id, d.line_id, d.period, d.account_id, d.dept_id, d.entity_id,
       IFF(a.account_type = 'Revenue' OR d.account_id = '7000', IFF(d.amount_usd < 0, -d.amount_usd, 0), IFF(d.amount_usd > 0, d.amount_usd, 0)) AS debit_usd,
       IFF(a.account_type = 'Revenue' OR d.account_id = '7000', IFF(d.amount_usd > 0, d.amount_usd, 0), IFF(d.amount_usd < 0, -d.amount_usd, 0)) AS credit_usd, d.memo
FROM FPA_LAB.ACCT.GL_DETAIL d JOIN FPA_LAB.ADM.ACCOUNTS a ON a.account_id = d.account_id
UNION ALL
SELECT x.je_id, x.je_id || '-OFFSET', MIN(x.period), h.offset_account_id, 'CORP', MIN(x.entity_id),
       GREATEST(SUM(x.cr) - SUM(x.dr), 0), GREATEST(SUM(x.dr) - SUM(x.cr), 0), 'Balancing entry'
FROM (SELECT d.je_id, d.period, d.entity_id,
             IFF(a.account_type = 'Revenue' OR d.account_id = '7000', IFF(d.amount_usd < 0, -d.amount_usd, 0), IFF(d.amount_usd > 0, d.amount_usd, 0)) AS dr,
             IFF(a.account_type = 'Revenue' OR d.account_id = '7000', IFF(d.amount_usd > 0, d.amount_usd, 0), IFF(d.amount_usd < 0, -d.amount_usd, 0)) AS cr
      FROM FPA_LAB.ACCT.GL_DETAIL d JOIN FPA_LAB.ADM.ACCOUNTS a ON a.account_id = d.account_id) x
JOIN FPA_LAB.ACCT.JE_HEADER h ON h.je_id = x.je_id GROUP BY x.je_id, h.offset_account_id;

CREATE OR REPLACE VIEW FPA_LAB.FIN.V_COMMITMENT_BURN AS
SELECT m.commitment_id, m.vendor, m.start_date, m.end_date, m.total_commit_usd,
       COALESCE(SUM(c.amount_usd), 0) AS consumed_usd,
       m.total_commit_usd - COALESCE(SUM(c.amount_usd), 0) AS remaining_usd,
       COALESCE(SUM(c.amount_usd), 0) / m.total_commit_usd AS pct_burned
FROM FPA_LAB.FIN.CLOUD_COMMITMENTS m
LEFT JOIN FPA_LAB.FIN.CLOUD_SPEND c ON c.vendor = m.vendor AND c.period BETWEEN m.start_date AND m.end_date
GROUP BY m.commitment_id, m.vendor, m.start_date, m.end_date, m.total_commit_usd;

CREATE OR REPLACE VIEW FPA_LAB.FIN.V_FA_RECON AS
SELECT s.period, SUM(s.depreciation_usd) AS register_depreciation_usd, SUM(s.nbv_usd) AS register_nbv_usd,
       COALESCE((SELECT SUM(g.amount_usd) FROM FPA_LAB.ACCT.GL_DETAIL g WHERE g.account_id = '6900' AND g.period = s.period), 0) AS gl_posted_usd,
       SUM(s.depreciation_usd) - COALESCE((SELECT SUM(g.amount_usd) FROM FPA_LAB.ACCT.GL_DETAIL g WHERE g.account_id = '6900' AND g.period = s.period), 0) AS unposted_usd
FROM FPA_LAB.FIN.FA_DEPRECIATION_SCHEDULE s GROUP BY s.period;

CREATE OR REPLACE VIEW FPA_LAB.FIN.V_PLAN_ALLOC_MIX AS
SELECT x.account_id, x.dept_id, x.cost_center, x.region, x.entity_id, x.amt / t.tot AS share
FROM (SELECT account_id, dept_id, cost_center, region, entity_id, SUM(ABS(amount_usd)) AS amt FROM FPA_LAB.ACCT.GL_DETAIL
      WHERE period BETWEEN '2026-02-01' AND '2027-01-01' GROUP BY account_id, dept_id, cost_center, region, entity_id) x
JOIN (SELECT account_id, dept_id, SUM(ABS(amount_usd)) AS tot FROM FPA_LAB.ACCT.GL_DETAIL
      WHERE period BETWEEN '2026-02-01' AND '2027-01-01' GROUP BY account_id, dept_id) t ON t.account_id = x.account_id AND t.dept_id = x.dept_id;
