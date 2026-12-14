import colorsys
import io
import math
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
    """Draws a full-width vector Monthly Net Spend bar chart."""
    m_df = metrics["monthly_df"]
    if m_df.empty:
        return

    pdf.set_font("Helvetica", "B", 11)
    pdf.set_text_color(15, 23, 42)
    pdf.cell(0, 7, "Monthly Net Spend", ln=True)

    chart_x, chart_y = 12, pdf.get_y() + 2
    chart_w, chart_h = 186, 40
    max_val = max(float(m_df["Amount"].max()), 10.0)

    pdf.set_draw_color(148, 163, 184)
    pdf.line(chart_x, chart_y + chart_h, chart_x + chart_w, chart_y + chart_h)

    n = len(m_df)
    slot_w = chart_w / max(n, 1)
    bar_w = min(slot_w * 0.50, 16)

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

    pdf.set_y(chart_y + chart_h + 9)

def _draw_category_donut_chart(pdf: FPDF, metrics: dict):
    """Draws a full-width Spend Share by Category donut chart with centered cutout and full legend labels."""
    d_df = metrics["donut_df"]
    if d_df.empty or d_df["Amount"].sum() <= 0:
        return

    if pdf.get_y() + 56 > 275:
        pdf.add_page()

    pdf.set_font("Helvetica", "B", 11)
    pdf.set_text_color(15, 23, 42)
    pdf.cell(0, 7, "Spend Share by Category", ln=True)

    y_start = pdf.get_y() + 2
    cx, cy = 48, y_start + 22
    outer_r, inner_r = 20, 11
    total_amt = float(d_df["Amount"].sum())

    palette = [
        (30, 58, 138),
        (2, 132, 199),
        (13, 148, 136),
        (217, 119, 6),
        (99, 102, 241),
        (148, 163, 184),
    ]

    start_deg = 90.0
    for idx, (_, row) in enumerate(d_df.iterrows()):
        amt = float(row["Amount"])
        if amt <= 0:
            continue
        sweep = (amt / total_amt) * 360.0
        end_deg = start_deg + sweep
        r, g, b = palette[idx % len(palette)]
        pdf.set_fill_color(r, g, b)

        steps = max(3, int(sweep / 2) + 1)
        pts = [(cx, cy)]
        for s in range(steps + 1):
            ang = math.radians(start_deg + (sweep * s / steps))
            pts.append((cx + outer_r * math.cos(ang), cy - outer_r * math.sin(ang)))
        pdf.polygon(pts, style="F")
        start_deg = end_deg

    # Centered white inner ellipse for donut cutout
    pdf.set_fill_color(255, 255, 255)
    pdf.ellipse(cx - inner_r, cy - inner_r, inner_r * 2, inner_r * 2, style="F")

    # Right-side Legend with full category names
    leg_x = 84
    leg_y = y_start + 3
    for idx, (_, row) in enumerate(d_df.iterrows()):
        r, g, b = palette[idx % len(palette)]
        pct = (float(row["Amount"]) / total_amt) * 100
        pdf.set_fill_color(r, g, b)
        pdf.rect(leg_x, leg_y + idx * 6.5 + 1.2, 3.2, 3.2, style="F")
        pdf.set_font("Helvetica", "", 8.5)
        pdf.set_text_color(15, 23, 42)
        pdf.set_xy(leg_x + 5, leg_y + idx * 6.5)
        pdf.cell(105, 5, f"{row['Category']}  ({pct:.1f}%)")

    pdf.set_y(y_start + 48)

def _draw_top_merchants_section(pdf: FPDF, card_merchants: dict, safe_sym: str):
    """Draws Top 5 Merchants horizontal bar charts per card with space for all 5 rows."""
    if not card_merchants:
        return

    if pdf.get_y() + 54 > 275:
        pdf.add_page()

    pdf.set_font("Helvetica", "B", 11)
    pdf.set_text_color(15, 23, 42)
    pdf.cell(0, 7, "Top 5 Merchants by Card", ln=True)
    pdf.ln(1)

    cards = list(card_merchants.items())
    col_w = 92
    gap = 6
    block_h = 44

    for pair_idx in range(0, len(cards), 2):
        pair = cards[pair_idx : pair_idx + 2]
        if pdf.get_y() + block_h > 275:
            pdf.add_page()

        y_box = pdf.get_y()
        for sub_idx, (card_name, m_df) in enumerate(pair):
            x_box = 10 + sub_idx * (col_w + gap)
            pdf.set_draw_color(203, 213, 225)
            pdf.set_fill_color(255, 255, 255)
            pdf.rect(x_box, y_box, col_w, block_h, style="D")

            pdf.set_xy(x_box + 3, y_box + 2.5)
            pdf.set_font("Helvetica", "B", 8.5)
            pdf.set_text_color(15, 23, 42)
            pdf.cell(col_w - 6, 5, str(card_name)[:38], ln=True)

            max_spend = max(float(m_df["Spend"].max()), 1.0)
            bar_max_w = 30
            row_y = y_box + 9.5

            for r_idx, (_, m_row) in enumerate(m_df.head(5).iterrows()):
                spend = float(m_row["Spend"])
                bw = (spend / max_spend) * bar_max_w
                lbl = str(m_row["MerchantLabel"])[:22]

                pdf.set_xy(x_box + 3, row_y + r_idx * 6.3)
                pdf.set_font("Helvetica", "", 6.5)
                pdf.set_text_color(51, 65, 85)
                pdf.cell(38, 5, lbl)

                if bw > 0:
                    pdf.set_fill_color(2, 132, 199)
                    pdf.rect(x_box + 42, row_y + r_idx * 6.3 + 1.0, bw, 3.0, style="F")

                pdf.set_xy(x_box + 42 + bw + 1.5, row_y + r_idx * 6.3)
                pdf.set_font("Helvetica", "B", 6.5)
                pdf.set_text_color(15, 23, 42)
                pdf.cell(16, 5, f"{safe_sym}{spend:,.0f}")

        pdf.set_y(y_box + block_h + 5)

def build_pdf_bytes(metrics: dict, sym: str = "$", card_merchants: dict | None = None) -> bytes:
    """Generates a device-independent executive PDF report with vertical charts and category tables."""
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
        pdf.ln(3)

    # Vertical Full-Width Charts
    _draw_monthly_bar_chart(pdf, metrics, safe_sym)
    _draw_category_donut_chart(pdf, metrics)

    # Top 5 Merchants by Card
    if card_merchants:
        _draw_top_merchants_section(pdf, card_merchants, safe_sym)

    # Category Summary Table
    if pdf.get_y() > 215:
        pdf.add_page()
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
        if pdf.get_y() > 235:
            pdf.add_page()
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
