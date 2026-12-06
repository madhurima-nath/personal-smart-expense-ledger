# Technical Architecture & Developer Guide

Personal Smart Expense Ledger is built with **Python** and **Streamlit**, hosted on **Streamlit Community Cloud** with a lightweight **GitHub Pages** entry redirect (`index.html`).

## Repository Structure

```text
personal-smart-expense-ledger/
├── index.html                  # GitHub Pages redirect entry point to the live Streamlit Cloud app
├── README.md                   # End-user guide and privacy summary
├── technical_architecture.md             # Technical architecture, pipeline design, and validation rules
├── requirements.txt            # Python package dependencies
└── src/
    ├── app.py                  # Main application router, session state manager, and global CSS
    ├── data/
    │   ├── countries.json      # Offline country codes, names, and ISO currency mappings
    │   ├── cities5000.json     # Offline global city dataset (population >= 5,000) for fast lookup
    │   └── us_states.json      # Offline US state code and name mapping
    ├── ui/
    │   ├── components.py       # Shared header, floating error modal, and copyright footer
    │   ├── page1_upload.py     # Page 1: Demo preview, Country -> State/City selector, and CSV uploader
    │   └── page2_ledger.py     # Page 2: KPIs, Plotly charts, and source-tinted category tables
    └── core/
        ├── validator.py        # Flexible schema resolution, global currency/date parsing, and PII checks
        ├── normaliser.py       # Sign polarity standardisation, bill payment exclusion, and deduplication
        ├── categoriser.py      # Recurrence detection, 100+ mile travel logic, and fuzzy category mapping
        ├── analytics.py        # KPI calculations, boundary spillover trimming, and chart aggregations
        └── sample_data.py      # Built-in 6-month multi-card dataset for Demo Expense Ledger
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
3. Run the app locally:
   ```bash
   streamlit run src/app.py
   ```

## Data Processing Pipeline

Uploaded CSVs flow sequentially through four core modules in `src/core/`:

1. **Validation & Ingestion (`validator.py`)**
   * Uses regex pattern matching and data-type content inference (`_resolve_columns`) to detect Date, Description, Category, Type, and Amount/Debit/Credit columns across varied card issuers (including `DD/MM/YYYY` date parsing for non-US countries, global currency symbols/codes, and parenthesized negative values).
   * Rejects files containing mixed currencies or personal/checking-account records, while preserving card payment rows for downstream polarity inference.

2. **Ledger Normalisation (`normaliser.py`)**
   * Infers sign polarity per uploaded file by inspecting card payment rows (`Payment`, `ACH Deposit`, `Autopay`) or dominant sign counts.
   * Normalizes purchases to positive values and refunds to negative values, filters out bill payments and reward redemptions, and deduplicates overlapping exports using `(NormDate, NormDesc, NormAmt, OccurrenceRank)`.

3. **Transaction Categorisation (`categoriser.py`)**
   * Applies a priority waterfall per transaction:
     1. **Recurrence Detection:** Flags merchants billed across 2+ distinct calendar months as recurring/fixed.
     2. **Direct Travel Detection:** Matches airlines, hotels, car rentals, and travel portals.
     3. **Category & Keyword Matching:** Matches card-supplied categories (exact substring + `rapidfuzz` `token_set_ratio`, with a built-in `difflib` fallback) followed by merchant keyword and fuzzy description matching.
     4. **Out-of-Town Travel Upgrade:** Uses offline city coordinates (`src/data/cities5000.json`, population >= 25,000) and Haversine distance to upgrade non-recurring purchases in cities 100+ miles outside the user's home metro area to `Travel & Vacation`.

4. **Dashboard Analytics (`analytics.py`)**
   * Trims boundary billing-lag spillover months (`<= 3` carry-over transactions when a `<= 366`-day window spans 13 calendar months) so period labels and monthly averages reflect accurate 12-month usage without dropping transactions from total spend.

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
| **Mixed Currencies** | Uploaded CSVs contain multiple distinct currency symbols/codes | File rejected: Mixed currencies detected (...). Please upload a standard card transactions CSV. |
| **Date Span > 12 Months** | Earliest to latest transaction spans more than 12 months (366 days) | File rejected: Date window exceeds 12 months (maximum 12 months allowed). Please upload a standard card transactions CSV. |
| **Zero Expenses** | Only `0.00` rows or bill payments remain | File rejected: No valid expense transactions found in the uploaded CSV. Please upload a standard card transactions CSV. |
