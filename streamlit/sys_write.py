"""Write path for the finance system (plan line items, comments, version actions, manual JE approval).
The SAME source runs (a) inside Snowflake as the owner's-rights procedure FPA_LAB.ADM.SP_APP_WRITE (sql/30 inlines this file)
and (b) locally against the DuckDB mock. It only writes to new tables: FIN.PLAN_LINE_ITEMS, ADM.COMMENTS, ADM.VERSIONS,
ADM.AUDIT_LOG, ACCT.JE_HEADER, ADM.ACCOUNTS (master-data attributes: account type and the two non-GAAP tags). Every call, including rejected ones, writes ADM.AUDIT_LOG.
Rules: edits need an OPEN version and a role with CAN_PLAN (budget owners only for their department);
lock/unlock/create need CAN_LOCK_VERSION; JE approval needs CAN_APPROVE_JE and approver != preparer;
account attribute edits need the FINANCE_ADMIN role."""
import json, time, random

P = "FPA_LAB."


def _q(session, sql, params=None):
    return session.sql(sql, params=params or []).collect()


def _perm(session, user, perm):
    rows = _q(session, f"SELECT COUNT(*) AS N FROM {P}ADM.USER_ROLES u JOIN {P}ADM.APP_ROLES r ON r.APP_ROLE = u.APP_ROLE "
                       f"JOIN {P}ADM.APP_USERS a ON a.USER_ID = u.USER_ID WHERE u.USER_ID = ? AND a.STATUS = 'ACTIVE' AND r.{perm}", [user])
    return rows[0][0] > 0


def _audit(session, user, action, otype, key, detail, outcome):
    eid = "AUD-%d%03d" % (int(time.time() * 1000), random.randint(0, 999))
    _q(session, f"INSERT INTO {P}ADM.AUDIT_LOG VALUES (?, CAST(CURRENT_TIMESTAMP AS TIMESTAMP), ?, ?, ?, ?, ?, ?)",
       [eid, user, action, otype, key, detail[:900], outcome])
    return eid


def _status(session, version):
    r = _q(session, f"SELECT STATUS FROM {P}ADM.VERSIONS WHERE VERSION_ID = ?", [version])
    return r[0][0] if r else None


def run(session, action, payload):
    p = json.loads(payload) if isinstance(payload, str) else payload
    user = p.get("user", "")
    if action == "SAVE_PLAN_LINES":
        v, per, a, d = p["version"], p["period"], p["account_id"], p["dept_id"]
        key = f"{v}|{per}|{a}|{d}"
        if _status(session, v) != "OPEN":
            _audit(session, user, action, "VERSION", key, "Rejected: version is locked", "REJECTED")
            return json.dumps({"ok": False, "reason": f"Version {v} is locked; edits are rejected."})
        if not _perm(session, user, "CAN_PLAN"):
            _audit(session, user, action, "VERSION", key, "Rejected: user has no planning permission", "REJECTED")
            return json.dumps({"ok": False, "reason": "Your role cannot edit plan line items."})
        owner = _q(session, f"SELECT COUNT(*) FROM {P}ADM.USER_ROLES WHERE USER_ID = ? AND APP_ROLE IN ('PLANNER','FINANCE_ADMIN')", [user])[0][0]
        udept = _q(session, f"SELECT DEPT_ID FROM {P}ADM.APP_USERS WHERE USER_ID = ?", [user])[0][0]
        if not owner and udept != d:
            _audit(session, user, action, "VERSION", key, "Rejected: budget owner outside own department", "REJECTED")
            return json.dumps({"ok": False, "reason": "Budget owners can edit only their own department."})
        _q(session, f"DELETE FROM {P}FIN.PLAN_LINE_ITEMS WHERE VERSION_ID = ? AND PERIOD = CAST(? AS DATE) AND ACCOUNT_ID = ? AND DEPT_ID = ?", [v, per, a, d])
        total = 0.0
        for i, ln in enumerate(p["lines"]):
            qty, rate = float(ln.get("QTY") or 0), float(ln.get("RATE") or 0)
            amt = round(qty * rate, 2); total += amt
            lid = ln.get("LINE_ITEM_ID") or "PLI-N%d%02d" % (int(time.time()), i)
            _q(session, f"INSERT INTO {P}FIN.PLAN_LINE_ITEMS VALUES (?, ?, CAST(? AS DATE), ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CAST(CURRENT_TIMESTAMP AS TIMESTAMP))",
               [lid, v, per, a, d, ln.get("ITEM_TYPE") or "OTHER", ln.get("ITEM_KEY") or lid, ln.get("ITEM_NAME") or "New line", ln.get("DRIVER") or "qty x rate", qty, rate, amt, user])
        _audit(session, user, action, "VERSION", key, f"Saved {len(p['lines'])} line items, total {total:,.2f}", "OK")
        return json.dumps({"ok": True, "total": round(total, 2), "lines": len(p["lines"])})
    if action == "ADD_COMMENT":
        cid = "CMT-%d" % int(time.time() * 1000)
        _q(session, f"INSERT INTO {P}ADM.COMMENTS VALUES (?, ?, CAST(? AS DATE), ?, ?, ?, ?, ?, 'OPEN', ?, CAST(CURRENT_TIMESTAMP AS TIMESTAMP))",
           [cid, p.get("version"), p.get("period"), p.get("account_id"), p.get("dept_id"), p.get("line_item_id"), p["text"][:2000], ",".join(p.get("mentions", [])), user])
        _audit(session, user, action, "COMMENT", cid, f"Comment on {p.get('version')}|{p.get('period')}|{p.get('account_id')}|{p.get('dept_id')}; mentions {','.join(p.get('mentions', []))}", "OK")
        return json.dumps({"ok": True, "comment_id": cid})
    if action == "SET_COMMENT_STATUS":
        _q(session, f"UPDATE {P}ADM.COMMENTS SET STATUS = ? WHERE COMMENT_ID = ?", [p["status"], p["comment_id"]])
        _audit(session, user, action, "COMMENT", p["comment_id"], f"Status -> {p['status']}", "OK")
        return json.dumps({"ok": True})
    if action in ("VERSION_LOCK", "VERSION_UNLOCK", "VERSION_CREATE"):
        v = p["version"]
        if not _perm(session, user, "CAN_LOCK_VERSION"):
            _audit(session, user, action, "VERSION", v, "Rejected: no version-admin permission", "REJECTED")
            return json.dumps({"ok": False, "reason": "Your role cannot create, lock or unlock versions."})
        if action == "VERSION_CREATE":
            src = p["copy_from"]
            if _status(session, v) is not None:
                return json.dumps({"ok": False, "reason": f"{v} already exists."})
            _q(session, f"INSERT INTO {P}ADM.VERSIONS VALUES (?, 'FORECAST', 2027, 'OPEN', ?, ?, CURRENT_DATE, NULL, NULL, ?)", [v, src, user, p.get("description", "")])
            _q(session, f"INSERT INTO {P}FIN.PLAN_LINE_ITEMS SELECT REPLACE(LINE_ITEM_ID, 'PLI', ?), ?, PERIOD, ACCOUNT_ID, DEPT_ID, ITEM_TYPE, ITEM_KEY, ITEM_NAME, DRIVER, QTY, RATE, AMOUNT_USD, ?, "
                        f"CAST(CURRENT_TIMESTAMP AS TIMESTAMP) FROM {P}FIN.PLAN_LINE_ITEMS WHERE VERSION_ID = ?", ["P" + v[-6:], v, user, src])
            _audit(session, user, action, "VERSION", v, f"Created by copying {src}", "OK")
            return json.dumps({"ok": True})
        new = "LOCKED" if action == "VERSION_LOCK" else "OPEN"
        _q(session, f"UPDATE {P}ADM.VERSIONS SET STATUS = ?, LOCKED_BY = ?, LOCKED_AT = CURRENT_DATE WHERE VERSION_ID = ? AND VERSION_TYPE NOT IN ('ACTUALS','MODEL')", [new, user, v])
        _audit(session, user, action, "VERSION", v, f"Status -> {new}", "OK")
        return json.dumps({"ok": True})
    if action in ("JE_APPROVE", "JE_REJECT"):
        je = p["je_id"]
        r = _q(session, f"SELECT PREPARED_BY, STATUS FROM {P}ACCT.JE_HEADER WHERE JE_ID = ?", [je])
        if not r or r[0][1] != "PENDING_APPROVAL":
            return json.dumps({"ok": False, "reason": "JE is not pending approval."})
        if not _perm(session, user, "CAN_APPROVE_JE") or r[0][0] == user:
            _audit(session, user, action, "JE", je, "Rejected: approver lacks permission or is the preparer (SoD)", "REJECTED")
            return json.dumps({"ok": False, "reason": "You cannot approve this entry (no approval right, or you prepared it)."})
        new = "APPROVED" if action == "JE_APPROVE" else "REJECTED"
        _q(session, f"UPDATE {P}ACCT.JE_HEADER SET STATUS = ?, APPROVED_BY = ? WHERE JE_ID = ?", [new, user, je])
        _audit(session, user, action, "JE", je, f"Status -> {new}", "OK")
        return json.dumps({"ok": True})
    if action == "UPDATE_ACCOUNT_ATTRS":
        acct = str(p.get("account_id", ""))
        _rej = lambda why: (_audit(session, user, action, "ACCOUNT", acct, "Rejected: " + why, "REJECTED"), json.dumps({"ok": False, "reason": why}))[1]
        if _q(session, f"SELECT COUNT(*) FROM {P}ADM.USER_ROLES u JOIN {P}ADM.APP_USERS a ON a.USER_ID = u.USER_ID WHERE u.USER_ID = ? AND a.STATUS = 'ACTIVE' AND u.APP_ROLE = 'FINANCE_ADMIN'", [user])[0][0] == 0:
            return _rej("Only FINANCE_ADMIN can edit master data.")
        cur = _q(session, f"SELECT ACCOUNT_TYPE, NON_GAAP_ADJUSTMENT, NON_GAAP_CATEGORY, NORMAL_BALANCE FROM {P}ADM.ACCOUNTS WHERE ACCOUNT_ID = ?", [acct])
        if not cur:
            return _rej(f"Unknown account {acct}.")
        typ = p.get("account_type") or cur[0][0]
        adj = p.get("non_gaap_adjustment") or cur[0][1]
        cat = p.get("non_gaap_category") if "non_gaap_category" in p else cur[0][2]
        t = _q(session, f"SELECT NORMAL_BALANCE, FAVORABLE_WHEN FROM {P}ADM.ACCOUNT_TYPES WHERE ACCOUNT_TYPE = ?", [typ])
        if not t:
            return _rej(f"{typ} is not an account type.")
        if adj not in ("Y", "N"):
            return _rej("non_gaap_adjustment must be Y or N.")
        if adj == "Y":
            if typ not in ("COGS", "OPEX", "OTHER_EXPENSE"):
                return _rej("Only COGS, OPEX or OTHER_EXPENSE accounts can be non-GAAP adjustments.")
            if not cat or _q(session, f"SELECT COUNT(*) FROM {P}ADM.NON_GAAP_CATEGORIES WHERE NON_GAAP_CATEGORY = ?", [cat])[0][0] == 0:
                return _rej("A non-GAAP category is required (SBC, Amortization of acquired intangibles, Acquisition-related, Restructuring, Other).")
        else:
            cat = None
        nb = cur[0][3] if typ == cur[0][0] else t[0][0]          # normal balance and favorable_when follow the type
        _q(session, f"UPDATE {P}ADM.ACCOUNTS SET ACCOUNT_TYPE = ?, NORMAL_BALANCE = ?, FAVORABLE_WHEN = ?, NON_GAAP_ADJUSTMENT = ?, NON_GAAP_CATEGORY = ? WHERE ACCOUNT_ID = ?",
           [typ, nb, t[0][1], adj, cat, acct])
        _audit(session, user, action, "ACCOUNT", acct, f"type {cur[0][0]} -> {typ}; non-GAAP {cur[0][1]}/{cur[0][2]} -> {adj}/{cat}", "OK")
        return json.dumps({"ok": True})
    return json.dumps({"ok": False, "reason": "unknown action"})
