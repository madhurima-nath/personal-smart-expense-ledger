import plotly.express as px
import streamlit as st

from core.analytics import compute_dashboard_metrics
from ui.components import render_footer

expandable_groups = {
    "Housing & Utilities": ["Housing", "Utilities"],
    "Transportation": ["Public Transit", "Rideshare", "Car, Gas & Insurance"],
    "Subscriptions & Installments": ["Subscriptions & Memberships", "Installments & Interest"],
    "Shopping": ["Shopping", "Entertainment", "Health & Medical"],
}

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

def render_page3(reset_callback):
    df = st.session_state.get("ledger_df")
    if df is None or df.empty:
        reset_callback()
        st.rerun()
        return

    metrics = compute_dashboard_metrics(df)

    col_title, col_home = st.columns([5, 1])
    with col_title:
        st.title("Personal Smart Expense Ledger")
        st.subheader(f"{metrics['period_label']}  |  {metrics['num_months']} Months")
    with col_home:
        st.write("")
        if st.button("🏠 Home", width="stretch"):
            reset_callback()
            st.rerun()

    if st.session_state.get("is_demo") and st.session_state.get("demo_previews"):
        with st.expander("Demo Input Files"):
            cols = st.columns(3, gap="medium")
            for idx, (label, preview_df) in enumerate(st.session_state["demo_previews"].items()):
                with cols[idx]:
                    st.markdown(f"**{label}**")
                    st.dataframe(preview_df, hide_index=True, width="stretch")

    st.write("")

    # 1. Top KPI Strip - Row 1: Overall Totals
    r1_c1, r1_c2, r1_c3 = st.columns(3, gap="large")
    with r1_c1:
        with st.container(border=True):
            st.metric("Total Net Spend", f"${metrics['total_net_spend']:,.0f}")
    with r1_c2:
        with st.container(border=True):
            st.metric("Core Monthly Avg", f"${metrics['monthly_routine_avg']:,.0f}")
    with r1_c3:
        with st.container(border=True):
            st.metric("Travel & Vacation", f"${metrics['travel_total']:,.0f}")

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
                    st.metric(f"#{idx + 1} · {icon} {cat_name}", f"${cat_val:,.0f}")
                else:
                    st.metric(f"#{idx + 1} Category", "$0")

    st.write("")

    # 2. Full-Width Monthly Net Spend Bar Chart
    with st.container(border=True):
        st.subheader("Monthly Net Spend")
        monthly_df = metrics["monthly_df"]
        max_y = monthly_df["Amount"].max() if not monthly_df.empty else 1000

        fig_bar = px.bar(
            monthly_df,
            x="MonthLabel",
            y="Amount",
            labels={"MonthLabel": "", "Amount": ""},
        )
        fig_bar.update_traces(
            marker_color="#0284C7",
            texttemplate="$%{y:,.0f}",
            textposition="outside",
            textfont=dict(size=13),
            hovertemplate="<b>%{x}</b><br>Net Spend: $%{y:,.0f}<extra></extra>",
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
                tickprefix="$",
                tickformat=",",
                showline=True,
                linecolor="#94A3B8",
                tickfont=dict(color="#0F172A", size=12),
                showgrid=False,
            ),
            plot_bgcolor="rgba(0,0,0,0)",
            paper_bgcolor="rgba(0,0,0,0)",
        )
        st.plotly_chart(fig_bar)

    st.write("")

    # 3. Spend Composition Side-by-Side (Category Share Doughnut + Fixed vs. Variable Spend)
    col_pie, col_split = st.columns([1, 1], gap="large")

    with col_pie:
        with st.container(border=True, height=410):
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
                hovertemplate="<b>%{label}</b><br>Total: $%{value:,.0f} (%{percent})<extra></extra>",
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
                height=320,
                margin=dict(l=10, r=10, t=10, b=40),
            )
            st.plotly_chart(fig_donut)

    with col_split:
        with st.container(border=True, height=410):
            st.subheader("Fixed vs. Variable Spend")
            fixed_amt = metrics["fixed_total"]
            var_amt = metrics["variable_total"]
            fixed_pct = metrics["fixed_pct"]
            var_pct = metrics["variable_pct"]

            st.write("")
            st.markdown(
                f"""
                <div style="width: 100%; background-color: #E2E8F0; border-radius: 8px; overflow: hidden; display: flex; height: 28px; margin-bottom: 36px;">
                    <div style="width: {fixed_pct:.1f}%; background-color: #1E3A8A; height: 100%;"></div>
                    <div style="width: {var_pct:.1f}%; background-color: #38BDF8; height: 100%;"></div>
                </div>
                """,
                unsafe_allow_html=True,
            )

            s1, s2 = st.columns(2, gap="medium")
            with s1:
                st.markdown(
                    "<span style='display:inline-block;width:11px;height:11px;background-color:#1E3A8A;border-radius:2px;margin-right:6px;'></span>"
                    "<strong>Fixed / Recurring</strong>",
                    unsafe_allow_html=True,
                )
                st.markdown(
                    f"<div style='font-size: 2rem; font-weight: 600; margin: 8px 0;'>${fixed_amt:,.0f}</div>",
                    unsafe_allow_html=True,
                )
                st.write(f"{fixed_pct:.0f}% of total spend")
            with s2:
                st.markdown(
                    "<span style='display:inline-block;width:11px;height:11px;background-color:#38BDF8;border-radius:2px;margin-right:6px;'></span>"
                    "<strong>Variable / Everyday</strong>",
                    unsafe_allow_html=True,
                )
                st.markdown(
                    f"<div style='font-size: 2rem; font-weight: 600; margin: 8px 0;'>${var_amt:,.0f}</div>",
                    unsafe_allow_html=True,
                )
                st.write(f"{var_pct:.0f}% of total spend")

    st.write("")

    # 4. Full-Width Category Summary Table (Every Category Expandable to Inspect Transactions)
    with st.container(border=True):
        st.subheader("Category Summary")
        summary_df = metrics["category_summary_df"]
        sub_df = metrics["subcategory_summary_df"]

        h1, h2, h3, h4 = st.columns([4, 1.5, 1.5, 1.5])
        h1.markdown("**Category**")
        h2.markdown("**Total Spend**")
        h3.markdown("**Monthly Average**")
        h4.markdown("**Share of Spend**")
        st.markdown("<hr style='margin: 6px 0 12px 0; border-color: #CBD5E1;'>", unsafe_allow_html=True)

        for _, row in summary_df.iterrows():
            cat = row["Category"]
            icon = category_icons.get(cat, "")
            c1, c2, c3, c4 = st.columns([4, 1.5, 1.5, 1.5])
            c1.write(f"{icon}  {cat}")
            c2.write(f"${row['Total']:,.2f}")
            c3.write(f"${row['MonthlyAvg']:,.2f}")
            c4.write(f"{row['Pct']:.1f}%")

            cat_txns = df[df["Category"] == cat].sort_values("Date", ascending=False)
            if not cat_txns.empty:
                with st.expander(f"View {cat} breakdown ({len(cat_txns)} transactions)"):
                    if cat in expandable_groups:
                        matching_subs = sub_df[sub_df["Category"] == cat]
                        for _, srow in matching_subs.iterrows():
                            sc1, sc2, sc3, sc4 = st.columns([4, 1.5, 1.5, 1.5])
                            sc1.write(f"**{srow['SubCategory']}**")
                            sc2.write(f"${srow['Total']:,.2f}")
                            sc3.write(f"${srow['MonthlyAvg']:,.2f}")
                            sc4.write(f"{srow['Pct']:.1f}%")
                        st.write("")

                    display_txns = cat_txns[["Date", "Description", "SubCategory", "Amount"]].copy()
                    display_txns["Date"] = display_txns["Date"].dt.strftime("%d %b %Y")
                    display_txns["Amount"] = display_txns["Amount"].map(lambda x: f"${x:,.2f}")
                    st.dataframe(display_txns, hide_index=True, width="stretch")

    st.write("")
    _, col_btn, _ = st.columns([2, 1, 2])
    with col_btn:
        if st.button("Start Over", width="stretch"):
            reset_callback()
            st.rerun()

    render_footer()