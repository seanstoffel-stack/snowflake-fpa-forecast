"""Operations > Reconciliations: bank-to-GL auto-match, AI-triaged exceptions, intercompany, JE review."""
import altair as alt
import streamlit as st

import theme as T


_MONEY = set()


def money(label, unit="$K"):
    """Money column shown in $K: the column is registered here and kdf() divides it by 1,000."""
    _MONEY.add(label)
    return T.money_column(label)


def kdf(df, **kw):
    return st.dataframe(T.to_k(df, [c for c in df.columns if c in _MONEY]), **kw)

T.page_header("Reconciliations & journal review", "Operations", "Operating account · January 2027")
s = T.run_query("SELECT auto_match_rate, auto_matched, items, exceptions, unreconciled_usd FROM FPA_LAB.OPS.V_RECON_SUMMARY")
if s.empty:
    T.empty_state("Reconciliation data is not loaded yet. Run the operations build (files 20 to 24).")
    st.stop()
r = s.iloc[0]
ic = T.run_query("SELECT ic_id, from_entity, to_entity, description, from_booked_usd, to_booked_usd, difference_usd, ic_status "
                 "FROM FPA_LAB.OPS.V_INTERCOMPANY_RECON ORDER BY ic_id")
je = T.run_query("SELECT je_id, posted_ts, source, account_id, amount_usd, prepared_by, approved_by, risk_score, flags, ai_review_note "
                 "FROM FPA_LAB.OPS.JE_REVIEW ORDER BY risk_score DESC, je_id")
T.kpi_tiles([
    {"label": "Auto-match rate", "value": T.fmt_pct(r["AUTO_MATCH_RATE"], 0), "delta": "%d of %d items" % (r["AUTO_MATCHED"], r["ITEMS"]), "good": True},
    {"label": "Open exceptions", "value": T.fmt_count(r["EXCEPTIONS"]), "delta": "triaged by Cortex", "good": None},
    {"label": "Bank vs GL difference", "value": T.fmt_num(r["UNRECONCILED_USD"]), "delta": "explained by exceptions"},
    {"label": "Intercompany breaks", "value": T.fmt_count((ic["IC_STATUS"] != "MATCHED").sum() if not ic.empty else 0), "good": False},
    {"label": "Journal entries flagged", "value": T.fmt_count(len(je)), "delta": "for controller review", "good": None},
])

T.card_title("Exceptions queue")
ex = T.run_query("SELECT reference, match_status, description, bank_amount_usd, gl_amount_usd, difference_usd, ai_category, ai_explanation, owner_role "
                 "FROM FPA_LAB.OPS.RECON_EXCEPTIONS ORDER BY ABS(difference_usd) DESC")
c1, c2 = st.columns([1, 2])
with c1:
    if not ex.empty:
        bar = alt.Chart(ex).mark_bar(color=T.BLUE).encode(
            y=alt.Y("AI_CATEGORY:N", title=None, sort="-x"), x=alt.X("count():Q", title="Items"),
            tooltip=[alt.Tooltip("AI_CATEGORY:N", title="Root cause"), alt.Tooltip("count():Q", title="Items")])
        T.show_chart(bar, 220)
with c2:
    kdf(ex.rename(columns={"REFERENCE": "Reference", "MATCH_STATUS": "Status", "DESCRIPTION": "Description",
                                                  "BANK_AMOUNT_USD": "Bank", "GL_AMOUNT_USD": "GL", "DIFFERENCE_USD": "Difference",
                                                  "AI_CATEGORY": "AI root cause", "AI_EXPLANATION": "AI suggested action", "OWNER_ROLE": "Owner"}),
                 hide_index=True, use_container_width=True, height=240,
                 column_config={"Bank": money("Bank"), "GL": money("GL"), "Difference": money("Difference")})
T.note("Match rule R1: same reference, same amount, value dates within 3 days. Cortex classifies and explains exceptions; "
       "it never changes amounts or clears items.")

c3, c4 = st.columns(2)
with c3:
    T.card_title("Intercompany matching")
    kdf(ic.rename(columns={"IC_ID": "Pair", "FROM_ENTITY": "From", "TO_ENTITY": "To", "DESCRIPTION": "Description",
                                    "FROM_BOOKED_USD": "From side", "TO_BOOKED_USD": "To side", "DIFFERENCE_USD": "Difference", "IC_STATUS": "Status"}),
                 hide_index=True, use_container_width=True, height=300,
                 column_config={"From side": money("From side"), "To side": money("To side"),
                                "Difference": money("Difference")})
with c4:
    T.card_title("Flux review: January vs December")
    fx = T.run_query("SELECT pnl_line, dec_2026_usd, jan_2027_usd, change_usd, change_pct, needs_explanation FROM FPA_LAB.OPS.V_FLUX ORDER BY ABS(change_usd) DESC")
    kdf(fx.rename(columns={"PNL_LINE": "P&L line", "DEC_2026_USD": "Dec 2026", "JAN_2027_USD": "Jan 2027", "CHANGE_USD": "Change",
                                    "CHANGE_PCT": "Change %", "NEEDS_EXPLANATION": "Explain"}),
                 hide_index=True, use_container_width=True, height=300,
                 column_config={"Dec 2026": money("Dec 2026"), "Jan 2027": money("Jan 2027"),
                                "Change": money("Change"), "Change %": st.column_config.NumberColumn("Change %", format="percent")})

T.card_title("Journal entries flagged for review")
if je.empty:
    T.empty_state("No flagged entries.")
else:
    for _, e in je.iterrows():
        with st.expander("%s · %s · score %d · %s" % (e["JE_ID"], T.fmt_num(e["AMOUNT_USD"]), e["RISK_SCORE"], e["FLAGS"])):
            st.markdown(T.md_safe("**Source** %s · **Account** %s · **Prepared by** %s · **Approved by** %s · **Posted** %s"
                                  % (e["SOURCE"], e["ACCOUNT_ID"], e["PREPARED_BY"], e["APPROVED_BY"], e["POSTED_TS"])))
            st.markdown(T.md_safe(e["AI_REVIEW_NOTE"]))
