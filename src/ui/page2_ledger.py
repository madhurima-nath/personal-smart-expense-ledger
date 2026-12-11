import colorsys
import re
import pandas as pd
import plotly.express as px
import streamlit as st

from core.analytics import compute_dashboard_metrics
from ui.components import render_footer

category_icons = {
    "Travel & Vacation": "✈️",
    "Housing & Utilities": "🏠",
    "Groceries": "🛒",
    "Restaurants & Dining": "🍽️",
    "Transportation": "🚇",
    "Subscriptions & Installments": "🔄",
    "Shopping": "🛍️",
    "Fees & Misc": "📎",
}

def _clean_zero(val: float, eps: float = 0.005) -> float:
    return 0.0 if abs(val) < eps else val

def _build_source_color_map(sources) -> dict:
    """Generates an unlimited number of distinct, soft pastel hex colors using golden-angle hue spacing."""
    unique_sources = sorted({str(s) for s in sources if str(s).strip()})
    color_map = {}
    for idx, src in enumerate(unique_sources):
        hue = (idx * 0.618033988749895) % 1.0
        r, g, b = colorsys.hls_to_rgb(hue, 0.95, 0.55)
        color_map[src] = f"#{int(r * 255):02X}{int(g * 255):02X}{int(b * 255):02X}"
    return color_map

def _top_merchants_by_card(df: pd.DataFrame, top_n: int = 5) -> dict:
    """Returns {source_label: DataFrame(MerchantLabel, Spend)} in ALL CAPS with returns matched and subtracted."""
    if df.empty or "SourceFile" not in df.columns:
        return {}

    net_df = df.copy()

    def _clean_label(desc: str) -> str:
        s = str(desc).strip()
        # 1. Strip return/refund tags
        s = re.sub(r"\(\s*(?:return|refund|credit|reversal)\s*\)", "", s, flags=re.IGNORECASE)
        s = re.sub(r"[-–—]\s*(?:return|refund|credit|reversal)\b", "", s, flags=re.IGNORECASE)
        s = re.sub(r"\b(?:return|refund|reversal)\b", "", s, flags=re.IGNORECASE)

        # 2. Strip store numbers, branch codes, suite/unit numbers, and order IDs
        s = re.sub(r"\s*\*\s*trip\b.*$", "", s, flags=re.IGNORECASE)
        s = re.sub(r"\b(?:store|loc|location|branch|unit|ste|suite|ll|fl|floor)\s*#?\s*[a-z0-9\-]+\b", "", s, flags=re.IGNORECASE)
        s = re.sub(r"#\s*[a-z0-9\-]+\b", "", s, flags=re.IGNORECASE)
        s = re.sub(r"\b(?:us)?\d{4,}\b", "", s, flags=re.IGNORECASE)
        s = re.sub(r"\b\d{3,}\b", "", s)

        # 3. Clean punctuation and return ALL CAPS
        s = re.sub(r"\.com\b", "", s, flags=re.IGNORECASE)
        s = re.sub(r"\s+", " ", s).strip(" -/*,:")
        return s.upper() if s else str(desc).strip().upper()

    net_df["MerchantLabel"] = net_df["Description"].map(_clean_label)
    result = {}

    for src in sorted(net_df["SourceFile"].dropna().astype(str).str.strip().unique()):
        sub = net_df[net_df["SourceFile"].astype(str).str.strip() == src].copy()

        # Sum positive purchases per merchant first
        pos_totals = (
            sub[sub["Amount"] > 0]
            .groupby("MerchantLabel")["Amount"]
            .sum()
            .to_dict()
        )

        # Subtract negative return/refund rows, matching by exact label or shared brand prefix
        for _, r_row in sub[sub["Amount"] < 0].iterrows():
            r_label = r_row["MerchantLabel"]
            r_amt = float(r_row["Amount"])  # negative
            if r_label in pos_totals:
                pos_totals[r_label] += r_amt
            else:
                r_words = [w for w in r_label.split() if len(w) >= 3]
                if r_words:
                    first_word = r_words[0]
                    candidates = [k for k in pos_totals if first_word in k.split()]
                    if candidates:
                        best_k = max(candidates, key=lambda k: pos_totals[k])
                        pos_totals[best_k] += r_amt

        rows = [
            {"MerchantLabel": k, "Spend": v}
            for k, v in pos_totals.items()
            if v > 0.005
        ]
        if rows:
            grouped = pd.DataFrame(rows).sort_values("Spend", ascending=False).head(top_n)
            clean_src = re.sub(r"\.(?:csv|txt)$", "", src, flags=re.IGNORECASE)
            result[clean_src] = grouped

    return result

    """Returns {source_label: DataFrame(MerchantLabel, Spend)} in ALL CAPS with returns matched and subtracted."""
    if df.empty or "SourceFile" not in df.columns:
        return {}

    net_df = df.copy()

    def _clean_label(desc: str) -> str:
        s = str(desc).strip()
        # 1. Strip return/refund tags
        s = re.sub(r"\(\s*(?:return|refund|credit|reversal)\s*\)", "", s, flags=re.IGNORECASE)
        s = re.sub(r"[-–—]\s*(?:return|refund|credit|reversal)\b", "", s, flags=re.IGNORECASE)
        s = re.sub(r"\b(?:return|refund|reversal)\b", "", s, flags=re.IGNORECASE)

        # 2. Strip store numbers, branch codes, suite/unit numbers, and order IDs
        s = re.sub(r"\s*\*\s*trip\b.*$", "", s, flags=re.IGNORECASE)
        s = re.sub(r"\b(?:store|loc|location|branch|unit|ste|suite|ll|fl|floor)\s*#?\s*[a-z0-9\-]+\b", "", s, flags=re.IGNORECASE)
        s = re.sub(r"#\s*[a-z0-9\-]+\b", "", s, flags=re.IGNORECASE)
        s = re.sub(r"\b(?:us)?\d{4,}\b", "", s, flags=re.IGNORECASE)
        s = re.sub(r"\b\d{3,}\b", "", s)

        # 3. Clean punctuation and return ALL CAPS
        s = re.sub(r"\.com\b", "", s, flags=re.IGNORECASE)
        s = re.sub(r"\s+", " ", s).strip(" -/*,:")
        return s.upper() if s else str(desc).strip().upper()

    net_df["MerchantLabel"] = net_df["Description"].map(_clean_label)
    result = {}

    for src in sorted(net_df["SourceFile"].dropna().astype(str).str.strip().unique()):
        sub = net_df[net_df["SourceFile"].astype(str).str.strip() == src].copy()

        # Sum positive purchases per merchant first
        pos_totals = (
            sub[sub["Amount"] > 0]
            .groupby("MerchantLabel")["Amount"]
            .sum()
            .to_dict()
        )

        # Subtract negative return/refund rows, matching by exact label or shared brand prefix
        for _, r_row in sub[sub["Amount"] < 0].iterrows():
            r_label = r_row["MerchantLabel"]
            r_amt = float(r_row["Amount"])  # negative
            if r_label in pos_totals:
                pos_totals[r_label] += r_amt
            else:
                r_words = [w for w in r_label.split() if len(w) >= 3]
                if r_words:
                    first_word = r_words[0]
                    candidates = [k for k in pos_totals if first_word in k.split()]
                    if candidates:
                        best_k = max(candidates, key=lambda k: pos_totals[k])
                        pos_totals[best_k] += r_amt

        rows = [
            {"MerchantLabel": k, "Spend": v}
            for k, v in pos_totals.items()
            if v > 0.005
        ]
        if rows:
            grouped = pd.DataFrame(rows).sort_values("Spend", ascending=False).head(top_n)
            clean_src = re.sub(r"\.(?:csv)$", "", src, flags=re.IGNORECASE)
            result[clean_src] = grouped

    return result

    for src in sorted(spend_df["SourceFile"].dropna().astype(str).str.strip().unique()):
        sub = spend_df[spend_df["SourceFile"].astype(str).str.strip() == src]
        grouped = (
            sub.groupby("MerchantLabel", as_index=False)
            .agg(Spend=("Amount", "sum"))
            .sort_values("Spend", ascending=False)
            .head(top_n)
        )
        clean_src = re.sub(r"\.(?:csv)$", "", src, flags=re.IGNORECASE)
        result[clean_src] = grouped

    return result

def _format_txn_table(sub_df, source_color_map=None, sym: str = "$"):
    out = sub_df.sort_values("Date", ascending=False).copy()
    out["Date"] = out["Date"].dt.strftime("%d %b %Y")
    out["Amount"] = out["Amount"].map(lambda x: f"{sym}{_clean_zero(x):,.2f}")

    if "SourceFile" in out.columns:
        out = out.rename(columns={"SourceFile": "Source"})
        out["Source"] = out["Source"].fillna("").astype(str).str.strip()
        display_df = out[["Date", "Description", "Amount", "Source"]]

        if source_color_map is None:
            source_color_map = _build_source_color_map(display_df["Source"].unique())

        def _tint_row(row):
            bg = source_color_map.get(str(row["Source"]).strip(), "")
            return [f"background-color: {bg}; color: #0F172A;" if bg else "" for _ in row]

        return display_df.style.apply(_tint_row, axis=1)

    return out[["Date", "Description", "Amount"]]

def render_page2(reset_callback):
    raw_df = st.session_state.get("ledger_df")
    if raw_df is None or raw_df.empty:
        reset_callback()
        st.rerun()
        return

    full_df = raw_df.copy()
    full_df["Date"] = pd.to_datetime(full_df["Date"], format="mixed")

    min_date = full_df["Date"].min().date()
    max_date = full_df["Date"].max().date()
    ledger_sig = (len(full_df), min_date, max_date)

    if st.session_state.get("_p2_ledger_sig") != ledger_sig:
        st.session_state["_p2_ledger_sig"] = ledger_sig
        st.session_state["p2_applied_start"] = min_date
        st.session_state["p2_applied_end"] = max_date
        st.session_state["p2_input_start"] = min_date
        st.session_state["p2_input_end"] = max_date

    if st.session_state["p2_input_end"] < st.session_state["p2_input_start"]:
        st.session_state["p2_input_end"] = st.session_state["p2_input_start"]

    def _reset_dates():
        st.session_state["p2_input_start"] = min_date
        st.session_state["p2_input_end"] = max_date
        st.session_state["p2_applied_start"] = min_date
        st.session_state["p2_applied_end"] = max_date

    applied_start = st.session_state["p2_applied_start"]
    applied_end = st.session_state["p2_applied_end"]

    mask = (full_df["Date"].dt.date >= applied_start) & (full_df["Date"].dt.date <= applied_end)
    df = full_df[mask].copy()

    metrics = compute_dashboard_metrics(df)
    sym = st.session_state.get("currency_symbol", "$")
    source_color_map = (
        _build_source_color_map(full_df["SourceFile"].dropna().astype(str).str.strip().unique())
        if "SourceFile" in full_df.columns
        else {}
    )

    col_title, col_home = st.columns([5, 1])
    with col_title:
        st.title("Personal Smart Expense Ledger")
        month_word = "Month" if metrics["num_months"] == 1 else "Months"
        st.subheader(f"{metrics['period_label']}  |  {metrics['num_months']} {month_word}")
    with col_home:
        st.write("")
        st.button("🏠 Home", on_click=reset_callback, width="stretch")

    days_span = (applied_end - applied_start).days + 1
    day_word = "day" if days_span == 1 else "days"
    m_word = "month" if metrics["num_months"] == 1 else "months"

    cal_min = min_date.replace(day=1)
    cal_max = (pd.Timestamp(max_date) + pd.offsets.MonthEnd(0)).date()

    with st.container(border=True):
        f_info, f_from, f_to, f_apply, f_reset = st.columns([2.2, 1.5, 1.5, 0.9, 0.9], vertical_alignment="bottom")
        with f_info:
            st.markdown("**Filter Date Range**")
            st.caption(f"Showing {days_span} {day_word} ({metrics['num_months']} {m_word}) · Format: YYYY/MM/DD")
        with f_from:
            pending_start = st.date_input(
                "From",
                min_value=cal_min,
                max_value=cal_max,
                format="YYYY/MM/DD",
                key="p2_input_start",
            )
        with f_to:
            pending_end = st.date_input(
                "To",
                min_value=pending_start,
                max_value=cal_max,
                format="YYYY/MM/DD",
                key="p2_input_end",
            )
        with f_apply:
            has_unapplied = (pending_start != applied_start) or (pending_end != applied_end)
            if st.button("Apply", type="primary", disabled=not has_unapplied, width="stretch"):
                clamped_start = max(min_date, min(pending_start, max_date))
                clamped_end = max(clamped_start, min(pending_end, max_date))
                st.session_state["p2_applied_start"] = clamped_start
                st.session_state["p2_applied_end"] = clamped_end
                st.rerun()
        with f_reset:
            is_filtered = (applied_start != min_date) or (applied_end != max_date) or has_unapplied
            st.button("Reset", on_click=_reset_dates, disabled=not is_filtered, width="stretch")

    if st.session_state.get("is_demo") and st.session_state.get("demo_previews"):
        with st.expander("Demo Input Files"):
            cols = st.columns(3, gap="medium")
            for idx, (label, preview_df) in enumerate(st.session_state["demo_previews"].items()):
                with cols[idx]:
                    st.markdown(f"**{label}**")
                    st.dataframe(preview_df, hide_index=True, width="stretch")

    if df.empty:
        st.info("No transactions found in the selected date range. Adjust the dates and click **Apply**, or click **Reset**.")
        render_footer()
        return

    st.write("")

    # 1. Top KPI Strip - Row 1: Overall Totals
    r1_c1, r1_c2, r1_c3 = st.columns(3, gap="large")
    with r1_c1:
        with st.container(border=True):
            st.metric("Total Net Spend", f"{sym}{_clean_zero(metrics['total_net_spend']):,.0f}")
    with r1_c2:
        with st.container(border=True):
            st.metric(
                "Core Monthly Avg (Excl. Travel)",
                f"{sym}{_clean_zero(metrics['monthly_routine_avg']):,.0f}",
                help="Average monthly spend after excluding Travel & Vacation expenses.",
            )
    with r1_c3:
        with st.container(border=True):
            st.metric("Travel & Vacation", f"{sym}{_clean_zero(metrics['travel_total']):,.0f}")

    st.write("")
    st.markdown("**Top 3 Spending Categories (Excluding Housing & Utilities)**")

    # Row 2: Top 3 Categories (Housing Excluded)
    r2_c1, r2_c2, r2_c3 = st.columns(3, gap="large")
    top3 = metrics["top_3_categories"]
    for idx, col in enumerate([r2_c1, r2_c2, r2_c3]):
        with col:
            with st.container(border=True):
                if idx < len(top3):
                    cat_name, cat_val = top3[idx]
                    icon = category_icons.get(cat_name, "")
                    st.metric(f"#{idx + 1} · {icon} {cat_name}", f"{sym}{_clean_zero(cat_val):,.0f}")
                else:
                    st.metric(f"#{idx + 1} Category", f"{sym}0")

    st.write("")

    # 2. Full-Width Monthly Net Spend Bar Chart
    with st.container(border=True):
        st.subheader("Monthly Net Spend")
        monthly_df = metrics["monthly_df"]
        max_y = monthly_df["Amount"].max() if not monthly_df.empty else 1000
        max_y = max(max_y, 10)

        fig_bar = px.bar(
            monthly_df,
            x="MonthLabel",
            y="Amount",
            labels={"MonthLabel": "", "Amount": ""},
        )
        fig_bar.update_traces(
            marker_color="#0284C7",
            texttemplate=f"{sym}%{{y:,.0f}}",
            textposition="outside",
            textfont=dict(size=13),
            hovertemplate=f"<b>%{{x}}</b><br>Net Spend: {sym}%{{y:,.0f}}<extra></extra>",
        )
        fig_bar.update_layout(
            height=300,
            margin=dict(l=10, r=10, t=20, b=10),
            xaxis=dict(
                showline=True,
                linecolor="#94A3B8",
                tickfont=dict(size=13),
            ),
            yaxis=dict(
                range=[0, max_y * 1.25],
                tickprefix=sym,
                tickformat=",",
                showline=True,
                linecolor="#94A3B8",
                tickfont=dict(size=12),
                showgrid=False,
            ),
            plot_bgcolor="rgba(0,0,0,0)",
            paper_bgcolor="rgba(0,0,0,0)",
        )
        st.plotly_chart(fig_bar, width="stretch")

    st.write("")

    # 3. Spend Composition Side-by-Side (Category Share Doughnut + Top 5 Merchants by Card)
    col_pie, col_merch = st.columns([1, 1], gap="large")

    with col_pie:
        with st.container(border=True, height=430):
            st.subheader("Spend Share by Category")
            fig_donut = px.pie(
                metrics["donut_df"],
                names="Category",
                values="Amount",
                hole=0.55,
                color_discrete_sequence=["#1E3A8A", "#0284C7", "#0D9488", "#D97706", "#6366F1", "#94A3B8"],
            )
            fig_donut.update_traces(
                textposition="inside",
                textinfo="percent",
                hovertemplate=f"<b>%{{label}}</b><br>Total: {sym}%{{value:,.0f}} (%{{percent}})<extra></extra>",
            )
            fig_donut.update_layout(
                showlegend=True,
                legend=dict(
                    orientation="h",
                    yanchor="top",
                    y=-0.05,
                    xanchor="center",
                    x=0.5,
                    font=dict(size=11),
                ),
                height=330,
                margin=dict(l=10, r=10, t=10, b=40),
            )
            st.plotly_chart(fig_donut, width="stretch")

    with col_merch:
        with st.container(border=True, height=430):
            st.subheader("Top 5 Merchants by Card")
            card_merchants = _top_merchants_by_card(df, top_n=5)

            if not card_merchants:
                st.info("No merchant spend available for this period.")
            else:
                tab_names = list(card_merchants.keys())
                tabs = st.tabs(tab_names)
                for tab, card_name in zip(tabs, tab_names):
                    with tab:
                        m_df = card_merchants[card_name].iloc[::-1].copy()
                        max_x = float(m_df["Spend"].max()) if not m_df.empty else 100.0
                        max_x = max(max_x, 10.0)
                        m_df["BarLabel"] = m_df["Spend"].map(
                            lambda x: f" {sym}{_clean_zero(x):,.0f}"
                        )

                        fig_merch = px.bar(
                            m_df,
                            x="Spend",
                            y="MerchantLabel",
                            orientation="h",
                            text="BarLabel",
                            labels={"Spend": "", "MerchantLabel": ""},
                        )
                        fig_merch.update_traces(
                            marker_color="#0284C7",
                            textposition="outside",
                            textfont=dict(size=12),
                            cliponaxis=False,
                            hovertemplate=f"<b>%{{y}}</b><br>Total: {sym}%{{x:,.0f}}<extra></extra>",
                        )
                        fig_merch.update_layout(
                            height=295,
                            margin=dict(l=5, r=55, t=5, b=5),
                            xaxis=dict(
                                range=[0, max_x * 1.28],
                                showgrid=False,
                                showticklabels=False,
                                zeroline=False,
                            ),
                            yaxis=dict(
                                tickfont=dict(size=12),
                            ),
                            plot_bgcolor="rgba(0,0,0,0)",
                            paper_bgcolor="rgba(0,0,0,0)",
                        )
                        st.plotly_chart(fig_merch, width="stretch")

    st.write("")

    # 4. Full-Width Category Summary Table (Consistent Grouped Breakdown)
    with st.container(border=True):
        st.subheader("Category Summary")
        summary_df = metrics["category_summary_df"]

        h1, h2 = st.columns([5, 2])
        h1.markdown("**Category**")
        h2.markdown("**Total Spend**")
        st.markdown("<hr style='margin: 6px 0 12px 0; border-color: #CBD5E1;'>", unsafe_allow_html=True)

        for _, row in summary_df.iterrows():
            cat = row["Category"]
            icon = category_icons.get(cat, "")
            total_val = _clean_zero(row["Total"])

            c1, c2 = st.columns([5, 2])
            c1.write(f"{icon}  {cat}")
            c2.write(f"{sym}{total_val:,.2f}")

            cat_txns = df[df["Category"] == cat].sort_values("Date", ascending=False)
            if not cat_txns.empty:
                unique_subs = [s for s in cat_txns["SubCategory"].dropna().unique() if str(s).strip()]
                with st.expander(f"View {cat} transactions ({len(cat_txns)})"):
                    if len(unique_subs) > 1:
                        sub_totals = (
                            cat_txns.groupby("SubCategory")["Amount"]
                            .sum()
                            .sort_values(ascending=False)
                        )
                        for sub_name, sub_sum in sub_totals.items():
                            sub_group = cat_txns[cat_txns["SubCategory"] == sub_name]
                            sc1, sc2 = st.columns([5, 2])
                            sc1.markdown(f"**{sub_name}** ({len(sub_group)})")
                            sc2.markdown(f"**{sym}{_clean_zero(sub_sum):,.2f}**")
                            st.dataframe(_format_txn_table(sub_group, source_color_map, sym=sym), hide_index=True, width="stretch")
                    else:
                        st.dataframe(_format_txn_table(cat_txns, source_color_map, sym=sym), hide_index=True, width="stretch")

    st.write("")
    _, col_btn, _ = st.columns([2, 1, 2])
    with col_btn:
        st.button("Start Over", on_click=reset_callback, width="stretch")

    render_footer()
