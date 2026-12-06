# Technical Architecture & Developer Guide

Personal Smart Expense Ledger is built with **Python** and **Streamlit**, compiled to WebAssembly in the browser via **Stlite** (`@stlite/mountable`) for serverless hosting on GitHub Pages.

## Repository Structure

```text
personal-smart-expense-ledger/
├── index.html                  # Browser entry point mounting Stlite and loading Python modules
├── README.md                   # End-user guide and category overview
├── ARCHITECTURE.md             # Technical architecture, pipeline design, and validation rules
├── requirements.txt            # Python package dependencies for local development
└── src/
    ├── app.py                  # Main application router and Streamlit session state manager
    ├── ui/
    │   ├── components.py       # Shared header, error modal dialog, and copyright footer
    │   ├── page1_upload.py     # Page 1: Landing, privacy notice, demo loader, and CSV uploader
    │   ├── page2_setup.py      # Page 2: Dependent State -> City selector (geonamescache) and date preview
    │   └── page3_ledger.py     # Page 3: Plotly charts, KPI cards, and source-tinted category tables
    └── core/
        ├── validator.py        # Flexible schema resolution, PII detection, and file rejection rules
        ├── normaliser.py       # Sign polarity detection, bill payment exclusion, and deduplication
        ├── categoriser.py      # Recurrence detection, 100+ mile travel logic, and fuzzy category mapping
        ├── analytics.py        # KPI calculations, boundary spillover trimming, and chart aggregations
        └── sample_data.py      # Built-in dataset for Demo Expense Ledger
```

## Local Development

1. Create and activate a virtual environment:
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   ```
2. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
3. Run the Streamlit server locally:
   ```bash
   streamlit run src/app.py
   ```
4. To test the Stlite WebAssembly build locally before pushing to GitHub Pages:
   ```bash
   python3 -m http.server 8000
   ```
   Then open `http://localhost:8000` in your browser.

## Data Processing Pipeline

Uploaded files flow sequentially through four core modules in `src/core/`:

1. **Validation & Ingestion (`validator.py`)**
   * Uses regex pattern matching and data-type content inference (`_resolve_columns`) to detect Date, Description, Category, Type, and Amount/Debit/Credit columns across varied issuer formats (including currency-labeled headers like `Amount (USD)` and parenthesized negative numbers).
   * Preserves card payment rows so downstream polarity detection can infer debit/credit conventions.

2. **Ledger Normalisation (`normaliser.py`)**
   * Infers sign polarity per uploaded file by inspecting card payment rows (`Payment`, `ACH Deposit`, `Autopay`) or dominant sign counts.
   * Normalizes purchases to positive values and refunds to negative values, strips out bill payments and reward redemptions, and deduplicates overlapping CSV exports using `(NormDate, NormDesc, NormAmt, OccurrenceRank)`.

3. **Transaction Categorisation (`categoriser.py`)**
   * Applies a priority waterfall per row:
     1. **Recurrence Detection:** Flags merchants billed across 2+ distinct calendar months as recurring/fixed.
     2. **Direct Travel Detection:** Matches airlines, hotels, car rentals, and travel portals.
     3. **Category & Keyword Matching:** Matches card-supplied categories (exact substring + `rapidfuzz` `token_set_ratio` with a `difflib` fallback for Pyodide) followed by merchant keyword and fuzzy description matching.
     4. **Out-of-Town Travel Upgrade:** Uses offline US city coordinates (`geonamescache`, population >= 25,000) and Haversine distance to upgrade non-recurring purchases in US cities 100+ miles outside the user's home metro area to `Travel & Vacation`.

4. **Dashboard Analytics (`analytics.py`)**
   * Trims boundary billing-lag spillover months (`<= 3` carry-over transactions when a `<= 366`-day window spans 13 calendar months) so period labels and monthly averages reflect true 12-month usage without dropping transactions from total spend.

## Validation & Rejection Rules

| Check | Trigger Condition | Rejection Message |
| :--- | :--- | :--- |
| **File Type** | Extension is not `.csv` | Only CSV files are accepted. Please upload a standard card transactions CSV. |
| **Empty / Corrupt** | Zero bytes, unreadable encoding, or 0 rows | File rejected: The uploaded CSV file is empty or unreadable. Please upload a standard card transactions CSV. |
| **File Size** | Exceeds 10 MB | File rejected: File is too large. Please upload a standard card transactions CSV. |
| **PII Headers / Content** | Card numbers (PAN), SSNs, emails, full names, or street addresses | File rejected: Personal information or account details detected. Please upload a standard card transactions CSV. |
| **Bank Account Activity** | Running balance, check numbers, payroll, Zelle, wire transfers, ATM activity | File rejected: Checking or savings account activity detected. Please upload a standard card transactions CSV. |
| **Missing Schema** | Unable to resolve Date, Description, or Amount/Debit/Credit columns | File rejected: Invalid or missing transaction details. Please upload a standard card transactions CSV. |
| **Invalid Dates** | Any unparseable or blank date cell | File rejected: Invalid or missing transaction dates. Please upload a standard card transactions CSV. |
| **Date Span > 12 Months** | Earliest to latest transaction exceeds 366 days | File rejected: Date window exceeds 12 months (maximum 12 months allowed). Please upload a standard card transactions CSV. |
| **Zero Expenses** | Only `$0.00` rows or bill payments remain | File rejected: No valid expense transactions found in the uploaded CSV. Please upload a standard card transactions CSV. |
