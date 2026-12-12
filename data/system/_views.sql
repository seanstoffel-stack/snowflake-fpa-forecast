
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
