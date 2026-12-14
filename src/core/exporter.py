import colorsys
import io
import re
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

def _draw_monthly_bar_chart(pdf: FPDF, metrics: dict, safe_sym: str):
    """Draws a vector Monthly Net Spend bar chart directly onto the PDF canvas."""
    m_df = metrics["monthly_df"]
    if m_df.empty:
        return

    pdf.set_font("Helvetica", "B", 11)
    pdf.set_text_color(15, 23, 42)
    pdf.cell(0, 7, "Monthly Net Spend", ln=True)

    chart_x, chart_y = 12, pdf.get_y() + 2
    chart_w, chart_h = 186, 42
    max_val = max(float(m_df["Amount"].max()), 10.0)

    # Baseline axis
    pdf.set_draw_color(148, 163, 184)
    pdf.line(chart_x, chart_y + chart_h, chart_x + chart_w, chart_y + chart_h)

    n = len(m_df)
    slot_w = chart_w / max(n, 1)
    bar_w = min(slot_w * 0.55, 16)

    for idx, (_, row) in enumerate(m_df.iterrows()):
        amt = float(row["Amount"])
        bar_h = (amt / max_val) * (chart_h - 8) if amt > 0 else 0
        bx = chart_x + idx * slot_w + (slot_w - bar_w) / 2
        by = chart_y + chart_h - bar_h

        if bar_h > 0:
            pdf.set_fill_color(2, 132, 199)
            pdf.rect(bx, by, bar_w, bar_h, style="F")

        pdf.set_font("Helvetica", "", 6.5)
        pdf.set_text_color(15, 23, 42)
        pdf.set_xy(chart_x + idx * slot_w, max(chart_y, by - 4.5))
        pdf.cell(slot_w, 4, f"{safe_sym}{amt:,.0f}", align="C")

        pdf.set_text_color(71, 85, 105)
        pdf.set_xy(chart_x + idx * slot_w, chart_y + chart_h + 1)
        pdf.cell(slot_w, 4, str(row["MonthLabel"]), align="C")

    pdf.set_y(chart_y + chart_h + 8)

def build_pdf_bytes(metrics: dict, sym: str = "$") -> bytes:
    """Generates a device-independent executive PDF report using pure fpdf2 vector graphics."""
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

    # Vector Monthly Spend Bar Chart
    _draw_monthly_bar_chart(pdf, metrics, safe_sym)

    # Category Summary Table with Visual Share Bar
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
