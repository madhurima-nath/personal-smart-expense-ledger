import colorsys
import io
import re
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from fpdf import FPDF
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

def _pdf_safe_currency(sym: str) -> str:
    """Maps non-Latin currency symbols to ASCII codes so standard PDF fonts render cleanly on any device."""
    mapping = {
        "₹": "INR ",
        "¥": "JPY ",
        "₩": "KRW ",
        "€": "EUR ",
        "£": "GBP ",
    }
    s = (sym or "$").strip()
    return mapping.get(s, sym)

def _source_hex_map(sources) -> dict:
    unique_sources = sorted({str(s) for s in sources if str(s).strip()})
    color_map = {}
    for idx, src in enumerate(unique_sources):
        hue = (idx * 0.618033988749895) % 1.0
        r, g, b = colorsys.hls_to_rgb(hue, 0.94, 0.50)
        color_map[src] = f"{int(r * 255):02X}{int(g * 255):02X}{int(b * 255):02X}"
    return color_map

def build_excel_bytes(active_df: pd.DataFrame, sym: str = "$") -> bytes:
    """Generates a single-sheet, AutoFiltered .xlsx file ('All Transactions') for the active date window."""
    out = active_df.sort_values("Date", ascending=False).copy()
    out["Date"] = pd.to_datetime(out["Date"], format="mixed")

    export_df = pd.DataFrame({
        "Date": out["Date"].dt.strftime("%Y-%m-%d"),
        "Month": out["Date"].dt.strftime("%Y-%m"),
        "Description": out["Description"].astype(str),
        "Category": out["Category"].astype(str),
        "Sub-Category": out["SubCategory"].astype(str),
        "Amount": pd.to_numeric(out["Amount"], errors="coerce").fillna(0.0).round(2),
        "Card / Source": out["SourceFile"].fillna("").astype(str).str.replace(
            r"\.(?:csv|xlsx?|txt)$", "", regex=True, flags=re.IGNORECASE
        ),
    })

    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        export_df.to_excel(writer, index=False, sheet_name="All Transactions")
        ws = writer.sheets["All Transactions"]

        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions

        header_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
        header_font = Font(color="FFFFFF", bold=True, size=11)
        for col_idx in range(1, len(export_df.columns) + 1):
            cell = ws.cell(row=1, column=col_idx)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="left", vertical="center")

        color_map = _source_hex_map(export_df["Card / Source"].unique())
        num_fmt = f'"{sym}"#,##0.00;("{sym}"#,##0.00);"-"'

        for row_idx, (_, row) in enumerate(export_df.iterrows(), start=2):
            hex_bg = color_map.get(row["Card / Source"], "")
            row_fill = PatternFill(start_color=hex_bg, end_color=hex_bg, fill_type="solid") if hex_bg else None
            for col_idx in range(1, len(export_df.columns) + 1):
                cell = ws.cell(row=row_idx, column=col_idx)
                if row_fill:
                    cell.fill = row_fill
                if col_idx == 6:
                    cell.number_format = num_fmt

        for col_idx, col_name in enumerate(export_df.columns, start=1):
            max_len = max(
                len(str(col_name)),
                int(export_df[col_name].astype(str).map(len).max()) if not export_df.empty else 10,
            )
            ws.column_dimensions[get_column_letter(col_idx)].width = min(max_len + 4, 48)

    return buf.getvalue()

def _render_charts_image(metrics: dict, sym: str) -> io.BytesIO:
    """Renders Monthly Net Spend bar chart and Category Share donut chart into a crisp PNG buffer."""
    fig, (ax_bar, ax_pie) = plt.subplots(1, 2, figsize=(11, 3.8), dpi=220)
    fig.patch.set_facecolor("white")

    # 1. Monthly Net Spend Bar Chart
    m_df = metrics["monthly_df"]
    if not m_df.empty:
        bars = ax_bar.bar(m_df["MonthLabel"], m_df["Amount"], color="#0284C7", width=0.55)
        max_y = max(float(m_df["Amount"].max()), 10.0)
        ax_bar.set_ylim(0, max_y * 1.25)
        for bar in bars:
            h = bar.get_height()
            ax_bar.text(
                bar.get_x() + bar.get_width() / 2,
                h + max_y * 0.03,
                f"{sym}{h:,.0f}",
                ha="center",
                va="bottom",
                fontsize=7.5,
                color="#0F172A",
            )
    ax_bar.set_title("Monthly Net Spend", fontsize=10.5, fontweight="bold", loc="left", color="#0F172A", pad=10)
    ax_bar.spines["top"].set_visible(False)
    ax_bar.spines["right"].set_visible(False)
    ax_bar.spines["left"].set_color("#94A3B8")
    ax_bar.spines["bottom"].set_color("#94A3B8")
    ax_bar.tick_params(axis="x", labelsize=8, rotation=20)
    ax_bar.tick_params(axis="y", labelsize=8)

    # 2. Category Share Donut Chart
    d_df = metrics["donut_df"]
    colors = ["#1E3A8A", "#0284C7", "#0D9488", "#D97706", "#6366F1", "#94A3B8"]
    if not d_df.empty and d_df["Amount"].sum() > 0:
        wedges, _ = ax_pie.pie(
            d_df["Amount"],
            colors=colors[: len(d_df)],
            startangle=90,
            wedgeprops=dict(width=0.45, edgecolor="white"),
        )
        total_amt = float(d_df["Amount"].sum())
        legend_labels = [
            f"{row['Category']} ({(row['Amount'] / total_amt) * 100:.0f}%)"
            for _, row in d_df.iterrows()
        ]
        ax_pie.legend(
            wedges,
            legend_labels,
            loc="center left",
            bbox_to_anchor=(0.95, 0.5),
            fontsize=7.5,
            frameon=False,
        )
    ax_pie.set_title("Spend Share by Category", fontsize=10.5, fontweight="bold", loc="left", color="#0F172A", pad=10)

    plt.tight_layout()
    img_buf = io.BytesIO()
    fig.savefig(img_buf, format="png", bbox_inches="tight", dpi=220)
    plt.close(fig)
    img_buf.seek(0)
    return img_buf

def build_pdf_bytes(metrics: dict, sym: str = "$") -> bytes:
    """Generates a device-independent executive PDF report with KPIs, charts, and category tables."""
    safe_sym = _pdf_safe_currency(sym)
    pdf = FPDF(orientation="P", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=True, margin=14)
    pdf.add_page()

    # Title & Period
    pdf.set_font("Helvetica", "B", 16)
    pdf.set_text_color(15, 23, 42)
    pdf.cell(0, 8, "Personal Smart Expense Ledger - Summary Report", ln=True)

    month_word = "Month" if metrics["num_months"] == 1 else "Months"
    pdf.set_font("Helvetica", "", 10)
    pdf.set_text_color(100, 116, 139)
    pdf.cell(0, 6, f"Period: {metrics['period_label']}  |  {metrics['num_months']} {month_word}", ln=True)
    pdf.ln(3)

    # KPI Row
    kpis = [
        ("Total Net Spend", f"{safe_sym}{metrics['total_net_spend']:,.0f}"),
        ("Core Monthly Avg (Excl. Travel)", f"{safe_sym}{metrics['monthly_routine_avg']:,.0f}"),
        ("Travel & Vacation", f"{safe_sym}{metrics['travel_total']:,.0f}"),
    ]
    col_w = 60
    y_start = pdf.get_y()
    for idx, (label, val) in enumerate(kpis):
        x = 10 + idx * (col_w + 5)
        pdf.set_xy(x, y_start)
        pdf.set_fill_color(248, 250, 252)
        pdf.set_draw_color(203, 213, 225)
        pdf.rect(x, y_start, col_w, 16, style="DF")
        pdf.set_xy(x + 3, y_start + 2)
        pdf.set_font("Helvetica", "", 8)
        pdf.set_text_color(100, 116, 139)
        pdf.cell(col_w - 6, 4, label, ln=True)
        pdf.set_x(x + 3)
        pdf.set_font("Helvetica", "B", 12)
        pdf.set_text_color(15, 23, 42)
        pdf.cell(col_w - 6, 7, val)

    pdf.set_y(y_start + 19)

    # Top 3 Non-Housing Categories Line
    top3 = metrics.get("top_3_categories", [])
    if top3:
        top3_str = "   |   ".join(f"#{i + 1} {cat}: {safe_sym}{val:,.0f}" for i, (cat, val) in enumerate(top3))
        pdf.set_font("Helvetica", "B", 8.5)
        pdf.set_text_color(51, 65, 85)
        pdf.cell(0, 6, f"Top Categories (Excl. Housing):  {top3_str}", ln=True)
        pdf.ln(2)

    # Embedded Charts
    chart_buf = _render_charts_image(metrics, safe_sym)
    pdf.image(chart_buf, x=10, w=190)
    chart_buf.close()
    pdf.ln(4)

    # Category Summary Table
    pdf.set_font("Helvetica", "B", 11)
    pdf.set_text_color(15, 23, 42)
    pdf.cell(0, 7, "Category Summary", ln=True)

    headers = ["Category", "Total Spend", "Monthly Avg", "Share"]
    widths = [85, 40, 40, 25]
    pdf.set_fill_color(15, 23, 42)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 9)
    for h, w in zip(headers, widths):
        pdf.cell(w, 7, h, border=1, fill=True, align="L" if h == "Category" else "R")
    pdf.ln()

    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(15, 23, 42)
    for idx, row in metrics["category_summary_df"].iterrows():
        fill = idx % 2 == 1
        pdf.set_fill_color(248, 250, 252)
        pdf.cell(widths[0], 6.5, str(row["Category"]), border=1, fill=fill)
        pdf.cell(widths[1], 6.5, f"{safe_sym}{row['Total']:,.2f}", border=1, fill=fill, align="R")
        pdf.cell(widths[2], 6.5, f"{safe_sym}{row['MonthlyAvg']:,.2f}", border=1, fill=fill, align="R")
        pdf.cell(widths[3], 6.5, f"{row['Pct']:.1f}%", border=1, fill=fill, align="R")
        pdf.ln()

    # Sub-Category Breakdown Table
    sub_df = metrics.get("subcategory_summary_df")
    if sub_df is not None and not sub_df.empty:
        pdf.ln(5)
        pdf.set_font("Helvetica", "B", 11)
        pdf.cell(0, 7, "Sub-Category Breakdown", ln=True)

        sub_headers = ["Category", "Sub-Category", "Total Spend", "Monthly Avg"]
        sub_widths = [60, 60, 35, 35]
        pdf.set_fill_color(15, 23, 42)
        pdf.set_text_color(255, 255, 255)
        pdf.set_font("Helvetica", "B", 9)
        for h, w in zip(sub_headers, sub_widths):
            pdf.cell(w, 7, h, border=1, fill=True, align="L" if h in {"Category", "Sub-Category"} else "R")
        pdf.ln()

        pdf.set_font("Helvetica", "", 8.5)
        pdf.set_text_color(15, 23, 42)
        sorted_sub = sub_df.sort_values(["Category", "Total"], ascending=[True, False]).reset_index(drop=True)
        for idx, row in sorted_sub.iterrows():
            fill = idx % 2 == 1
            pdf.set_fill_color(248, 250, 252)
            pdf.cell(sub_widths[0], 6, str(row["Category"]), border=1, fill=fill)
            pdf.cell(sub_widths[1], 6, str(row["SubCategory"]), border=1, fill=fill)
            pdf.cell(sub_widths[2], 6, f"{safe_sym}{row['Total']:,.2f}", border=1, fill=fill, align="R")
            pdf.cell(sub_widths[3], 6, f"{safe_sym}{row['MonthlyAvg']:,.2f}", border=1, fill=fill, align="R")
            pdf.ln()

    return bytes(pdf.output())
