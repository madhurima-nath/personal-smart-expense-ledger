# Technical Architecture

## Overview

**Personal Smart Expense Ledger** is a stateless, browser-session-only financial analytics web application built with **Python** and **Streamlit**. It ingests raw `.csv`, `.xls`, and `.xlsx` transaction exports from multiple credit and debit cards, normalizes sign polarity and deduplicates overlapping entries, categorizes spending across global currencies and geographies, and renders an interactive net-spend dashboard with in-memory PDF and Excel reporting.

## Repository Structure

```text
├── .streamlit/
│   └── config.toml              # Disables telemetry and raw UI error tracebacks
├── index.html                   # System-browser redirect & Android webview breakout
├── requirements.txt             # Python dependencies
├── README.md                    # User guide and privacy overview
├── technical_architecture.md    # System architecture and validation rules
└── src/
    ├── app.py                   # Entry point, session state, and 5-minute inactivity watchdog
    ├── core/
    │   ├── validator.py         # Multi-format parser, PII scrubber, and validation rules
    │   ├── normaliser.py        # Sign polarity alignment, payment filtering, deduplication
    │   ├── categoriser.py       # 9-stage global & multi-currency categorization waterfall
    │   ├── analytics.py         # KPI calculations, boundary-month trimming, aggregations
    │   ├── exporter.py          # In-memory executive PDF and AutoFiltered Excel generators
    │   └── sample_data.py       # 3-card synthetic NYC demo dataset
    ├── data/                    # Offline GeoNames city, US state, and country lookups
    └── ui/
        ├── components.py        # Shared header, footer, and floating validation error modal
        ├── page1_upload.py      # Location selector, demo launcher, and file upload workflow
        └── page2_ledger.py      # Interactive KPIs, Plotly charts, category tables, and exports
```

## Privacy & Ephemeral Session Architecture

* **Zero Persistence:** No database, server-side file storage, cookies, or local browser storage are used. All parsed data exists solely in `st.session_state` RAM for the active WebSocket session.
* **Automatic 5-Minute Inactivity Wipe (`src/app.py`):** A lightweight `@st.fragment(run_every="30s")` watchdog monitors `last_active_ts`. After 300 seconds (5 minutes) of inactivity, `reset_session()` wipes all session keys, invokes `gc.collect()` to release DataFrame memory immediately, and returns to Page 1.
* **Immediate Raw Byte Disposal (`src/core/validator.py`):** Raw file bytes are deleted (`del raw_bytes`) and garbage-collected immediately after extracting only scrubbed transaction columns; raw uploaded files are never stored in session state.
* **Telemetry & Traceback Suppression (`.streamlit/config.toml`):** `gatherUsageStats = false` disables telemetry, and `showErrorDetails = false` prevents raw stack traces or data snippets from rendering in the UI.
* **System Browser Routing (`index.html`):** Redirects visitors straight to the live app URL and breaks out of Android in-app webviews via `intent://` so standard browser download behavior works reliably across devices.

## Data Ingestion & Validation Pipeline (`src/core/validator.py`)

1. **File & Size Checks:** Accepts `.csv`, `.xls`, and `.xlsx` files up to **10 MB** per file; rejects PDFs, empty files, and unsupported formats.
2. **Multi-Sheet Excel & Metadata Header Detection:**
   * For `.xls` (`xlrd`) and `.xlsx` (`openpyxl`), scans all sheets by cell contents (ignoring tab names) within the first 30 rows to locate valid transaction headers (`Date` + ≥ 2 transaction keywords) and concatenates all matching transaction sheets.
   * For `.csv`, sniffs delimiters (`,`, `;`, `\t`, `|`) and skips leading bank statement metadata lines.
3. **Automated PII & Balance Column Removal:**
   * Drops columns matching sensitive headers (`card number`, `account number`, `ssn`, `iban`, `routing`, `address`, `email`, `phone`, `running balance`, etc.).
   * Scrubs embedded account/CIF/IBAN/IFSC/SSN/email/phone strings and Luhn-validated card PANs from `Description`.
4. **Data-Driven Date Column Selection:**
   * Uses the single date column if only one exists.
   * When multiple date columns exist (e.g., Transaction Date vs. Posted Date), compares parsed dates row-by-row and selects the column with later settled dates (`>=`).
5. **Cross-File Consistency Rules:**
   * Rejects uploads containing mixed currencies across files.
   * Enforces a maximum **366-day (12-month)** span from earliest to latest settled date across all uploaded files combined.

## Normalisation & Categorisation (`normaliser.py` & `categoriser.py`)

* **Sign Polarity & Payment Exclusion:** Standardizes purchases as positive (`+`) and refunds/credits as negative (`-`), while stripping card bill payments (`AUTOPAY`, `PAYMENT THANK YOU`, etc.) to prevent double-counting.
* **Exact-Date Deduplication:** Deduplicates copied sheets and overlapping boundary rows on `(NormDate, NormDesc, NormAmt, OccurrenceRank)` without removing legitimate repeat or recurring charges across dates.
* **9-Stage Categorisation Waterfall:** Combines behavioral local transit detection (≤ 35th percentile fare size), bank category mapping, cross-card merchant consensus, universal keyword/fuzzy matching (`rapidfuzz`), exact-amount recurring subscription detection (≥ 2 months), Haversine distance out-of-town travel detection (`≥ 100 km / 62.14 mi`), and refund-to-purchase category synchronization.

## Analytics & In-Memory Exports (`analytics.py` & `exporter.py`)

* **Boundary Month Trimming:** When a ≤ 366-day window spans 13 calendar months due to ≤ 3 carry-over rows on an edge month, trims the spillover month from the month denominator so monthly averages remain accurate.
* **Dynamic Page 2 Exports (`io.BytesIO()`):**
  * **Summary Report (`.pdf`):** Built with `matplotlib` + `fpdf2` containing KPI cards, Top 3 Non-Housing Categories, high-DPI Monthly Net Spend and Category Share charts, the 8-row Category Summary table, and the Sub-Category Breakdown table.
  * **All Transactions (`.xlsx`):** Built with `openpyxl` as a single frozen-header, AutoFiltered worksheet (`All Transactions`) with card color-tinting matching the dashboard.

## Local Setup

```bash
pip install -r requirements.txt
streamlit run src/app.py
```

