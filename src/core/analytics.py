import pandas as pd

top_level_order = [
    "Travel & Vacation",
    "Housing & Utilities",
    "Groceries",
    "Restaurants & Dining",
    "Transportation",
    "Subscriptions & Installments",
    "Shopping",
    "Fees & Misc",
]


def compute_dashboard_metrics(df: pd.DataFrame) -> dict:
    """Computes KPIs, monthly totals, fixed vs. variable split, and category summary tables."""
    df = df.copy()
    df["YearMonth"] = df["Date"].dt.to_period("M")

    # Trim boundary spillover month (<= 3 carry-over rows) when a <= 366-day window spans 13 calendar months
    month_counts = df["YearMonth"].value_counts().sort_index()
    active_months = month_counts.index
    if len(active_months) == 13 and (df["Date"].max() - df["Date"].min()).days <= 366:
        if month_counts.iloc[0] <= 3:
            active_months = active_months[1:]
        elif month_counts.iloc[-1] <= 3:
            active_months = active_months[:-1]

    header_dates = df[df["YearMonth"].isin(active_months)]["Date"]
    min_dt = header_dates.min() if not header_dates.empty else df["Date"].min()
    max_dt = header_dates.max() if not header_dates.empty else df["Date"].max()
    period_label = f"{min_dt.strftime('%b %Y')} - {max_dt.strftime('%b %Y')}"
    num_months = max(1, len(active_months))

    total_net_spend = df["Amount"].sum()
    travel_total = df[df["Category"] == "Travel & Vacation"]["Amount"].sum()
    routine_total = total_net_spend - travel_total
    monthly_routine_avg = routine_total / num_months

    # Top 3 Non-Housing Categories (so Rent does not mask actionable spending categories)
    non_housing_df = df[df["Category"] != "Housing & Utilities"]
    cat_totals = non_housing_df.groupby("Category")["Amount"].sum().sort_values(ascending=False)
    top_3_categories = [(cat, val) for cat, val in cat_totals.head(3).items()]

    # Monthly Net Spend DataFrame
    monthly_df = (
        df.groupby("YearMonth")["Amount"]
        .sum()
        .reset_index()
        .sort_values("YearMonth")
    )
    monthly_df["MonthLabel"] = monthly_df["YearMonth"].dt.strftime("%b %Y")

    # Fixed vs. Variable Split
    fixed_total = df[df["IsFixed"]]["Amount"].sum()
    variable_total = total_net_spend - fixed_total
    denom = total_net_spend if total_net_spend > 0 else 1.0
    fixed_pct = (fixed_total / denom) * 100
    variable_pct = (variable_total / denom) * 100

    # 8-Row Category Summary Table
    summary_rows = []
    for cat in top_level_order:
        val = df[df["Category"] == cat]["Amount"].sum()
        summary_rows.append(
            {
                "Category": cat,
                "Total": val,
                "MonthlyAvg": val / num_months,
                "Pct": (val / denom) * 100,
            }
        )
    category_summary_df = pd.DataFrame(summary_rows)

    # Sub-Category Summary Table
    sub_grouped = df.groupby(["Category", "SubCategory"])["Amount"].sum().reset_index()
    sub_grouped["MonthlyAvg"] = sub_grouped["Amount"] / num_months
    sub_grouped["Pct"] = (sub_grouped["Amount"] / denom) * 100
    sub_grouped = sub_grouped.rename(columns={"Amount": "Total"})

    # Doughnut Chart Data (Top 5 Categories + Other)
    sorted_cats = category_summary_df[category_summary_df["Total"] > 0].sort_values("Total", ascending=False)
    if len(sorted_cats) > 5:
        top5 = sorted_cats.head(5)[["Category", "Total"]].rename(columns={"Total": "Amount"})
        other_sum = sorted_cats.iloc[5:]["Total"].sum()
        other_row = pd.DataFrame([{"Category": "Other", "Amount": other_sum}])
        donut_df = pd.concat([top5, other_row], ignore_index=True)
    else:
        donut_df = sorted_cats[["Category", "Total"]].rename(columns={"Total": "Amount"})

    return {
        "period_label": period_label,
        "num_months": num_months,
        "total_net_spend": total_net_spend,
        "monthly_routine_avg": monthly_routine_avg,
        "travel_total": travel_total,
        "top_3_categories": top_3_categories,
        "monthly_df": monthly_df,
        "fixed_total": fixed_total,
        "variable_total": variable_total,
        "fixed_pct": fixed_pct,
        "variable_pct": variable_pct,
        "category_summary_df": category_summary_df,
        "subcategory_summary_df": sub_grouped,
        "donut_df": donut_df,
    }
