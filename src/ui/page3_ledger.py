import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from core.analytics import compute_dashboard_metrics
from ui.components import render_footer, render_header

expandable_groups = {
    "Housing & Utilities": ["Housing", "Utilities"],
    "Transportation": ["Public Transit", "Rideshare", "Car, Gas & Insurance"],
    "Subscriptions & Installments": ["Subscriptions & Memberships", "Installments & Interest"],
    "Shopping, Entertainment & Health": ["Shopping", "Entertainment", "Health & Medical"],
}


def render_page3(reset_callback):
    df = st.session_state.get("ledger_df")
    if df is None or df.empty:
        reset_callback()
        st.rerun()
        return

    metrics = compute_dashboard_metrics(df)

    render_header(f"{metrics['period_label']} · {metrics['num_months']} Months")

    if st.session_state.get("is_demo") and st.session_state.get("demo_previews"):
        with st.expander("Demo Input Sources (3 Card Files with Different Schemas)"):
            cols = st.columns(3)
            for idx, (label, preview_df) in enumerate(st.session_state["demo_previews"].items()):
                with cols[idx]:
                    st.caption(label)
                    st.dataframe(preview_df, hide_index=True, use_container_width=True)

    # 1. Top KPI Strip (2 Rows of 3 Cards)
    r1_c1, r1_c2, r1_c3 = st.columns(3)
    r1_c1.metric("Total Net Spend", f"${metrics['total_net_spend']:,.2f}")
    r1_c2.metric("Monthly Routine Average", f"${metrics['monthly_routine_avg']:,.2f}")
    r1_c3.metric("Travel & Trips", f"${metrics['travel_total']:,.2f}")

    r2_c1, r2_c2, r2_c3 = st.columns(3)
    top3 = metrics["top_3_categories"]
    for idx, col in enumerate([r2_c1, r2_c2, r2_c3]):
        if idx < len(top3):
            cat_name, cat_val = top3[idx]
            col.metric(f"#{idx + 1} Top Category", f"${cat_val:,.2f}", delta=cat_name, delta_color="off")
        else:
            col.metric(f"#{idx + 1} Top Category", "$0.00")

    st.write("")

    # 2. Spending Pace and Structure (Monthly Net Spend + Fixed vs. Variable)
    col_pace, col_split = st.columns([3, 2], gap="large")

    with col_pace:
        with st.container(border=True):
            st.subheader("Monthly Net Spend")
            fig_bar = px.bar(
                metrics["monthly_df"],
                x="MonthLabel",
                y="Amount",
                labels={"MonthLabel": "", "Amount": "Net Spend ($)"},
            )
            fig_bar.update_traces(marker_color="#0284C7")
            fig_bar.update_layout(height=300, margin=dict(l=10, r=10, t=10, b=10))
            st.plotly_chart(fig_bar, use_container_width=True)

    with col_split:
        with st.container(border=True):
            st.subheader("Fixed vs. Variable Spend")
            fixed_amt = metrics["fixed_total"]
            var_amt = metrics["variable_total"]
            fixed_pct = metrics["fixed_pct"]
            var_pct = metrics["variable_pct"]

            fig_split = go.Figure()
            fig_split.add_trace(
                go.Bar(
                    name=f"Fixed ({fixed_pct:.0f}%)",
                    y=["Spend"],
                    x=[fixed_pct],
                    orientation="h",
                    marker_color="#1E3A8A",
                )
            )
            fig_split.add_trace(
                go.Bar(
                    name=f"Variable ({var_pct:.0f}%)",
                    y=["Spend"],
                    x=[var_pct],
                    orientation="h",
                    marker_color="#38BDF8",
                )
            )
            fig_split.update_layout(
                barmode="stack",
                height=120,
                margin=dict(l=10, r=10, t=10, b=10),
                xaxis=dict(visible=False, range=[0, 100]),
                yaxis=dict(visible=False),
                legend=dict(orientation="h", yanchor="bottom", y=1.05, xanchor="left", x=0),
            )
            st.plotly_chart(fig_split, use_container_width=True)

            s1, s2 = st.columns(2)
            s1.metric("Fixed / Recurring", f"${fixed_amt:,.2f}", f"{fixed_pct:.1f}%", delta_color="off")
            s2.metric("Variable / Everyday", f"${var_amt:,.2f}", f"{var_pct:.1f}%", delta_color="off")

    st.write("")

    # 3. Category Breakdown (Doughnut Chart + Expandable Category Summary Table)
    col_pie, col_table = st.columns([2, 3], gap="large")

    with col_pie:
        with st.container(border=True):
            st.subheader("Spend Share by Category")
            fig_donut = px.pie(
                metrics["donut_df"],
                names="Category",
                values="Amount",
                hole=0.5,
            )
            fig_donut.update_traces(textposition="inside", textinfo="percent+label")
            fig_donut.update_layout(
                showlegend=False,
                height=340,
                margin=dict(l=10, r=10, t=10, b=10),
            )
            st.plotly_chart(fig_donut, use_container_width=True)

    with col_table:
        with st.container(border=True):
            st.subheader("Category Summary")
            summary_df = metrics["category_summary_df"]
            sub_df = metrics["subcategory_summary_df"]

            h1, h2, h3, h4 = st.columns([3, 1.5, 1.5, 1])
            h1.markdown("**Category**")
            h2.markdown("**Total**")
            h3.markdown("**Monthly Avg**")
            h4.markdown("**%**")

            for _, row in summary_df.iterrows():
                cat = row["Category"]
                c1, c2, c3, c4 = st.columns([3, 1.5, 1.5, 1])
                c1.write(cat)
                c2.write(f"${row['Total']:,.2f}")
                c3.write(f"${row['MonthlyAvg']:,.2f}")
                c4.write(f"{row['Pct']:.1f}%")

                if cat in expandable_groups:
                    with st.expander(f"View {cat} breakdown"):
                        matching_subs = sub_df[sub_df["Category"] == cat]
                        for _, srow in matching_subs.iterrows():
                            sc1, sc2, sc3, sc4 = st.columns([3, 1.5, 1.5, 1])
                            sc1.write(f"↳ {srow['SubCategory']}")
                            sc2.write(f"${srow['Total']:,.2f}")
                            sc3.write(f"${srow['MonthlyAvg']:,.2f}")
                            sc4.write(f"{srow['Pct']:.1f}%")

    st.write("")
    _, col_btn, _ = st.columns([2, 1, 2])
    with col_btn:
        if st.button("Start Over", use_container_width=True):
            reset_callback()
            st.rerun()

    render_footer()
