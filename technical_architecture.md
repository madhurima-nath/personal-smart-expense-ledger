# Technical Architecture & Developer Guide

Personal Smart Expense Ledger is a **Python** and **Streamlit** web app hosted on **Streamlit Community Cloud**, with a simple **GitHub Pages** redirect (`index.html`) at the main link.


## Repository Structure

personal-smart-expense-ledger/
├── index.html                  # Redirects visitors from GitHub Pages to the live Streamlit app
├── README.md                   # End-user guide and privacy overview
├── technical_architecture.md   # System architecture, data pipeline, and validation rules
├── requirements.txt            # Python package dependencies
└── src/
    ├── app.py                  # Main entry point, session state manager, page router, and CSS
    ├── data/
    │   ├── countries.json      # Offline country names, ISO codes, and default currencies
    │   ├── cities5000.json     # Offline global city dataset (population >= 5,000)
    │   └── us_states.json      # Offline US state codes and names
    ├── ui/
    │   ├── components.py       # Shared page header, error modal popup, and footer
    │   ├── page1_upload.py     # Upload screen: sample ledger preview, location picker, and file uploader
    │   └── page2_ledger.py     # Dashboard screen: date filter, KPI cards, Plotly charts, and category tables
    └── core/
        ├── validator.py        # File checks, delimiter detection, PII removal, and column mapping
        ├── normaliser.py       # Sign standardisation, card bill payment removal, and deduplication
        ├── categoriser.py      # Transaction categorisation, transit/subscription detection, and refund matching
        ├── analytics.py        # Dashboard metrics, monthly averages, and chart data preparation
        └── sample_data.py      # Built-in 6-month, 3-card sample dataset for the demo mode


## Running Locally

1. Create and activate a virtual environment:
   ```
        python3 -m venv .venv
        source .venv/bin/activate
   ```

2. Install required packages:

        pip install -r requirements.txt

3. Start the app:

        streamlit run src/app.py

**Offline Location Data:** Country, state, and city dropdowns load from the local JSON files in `src/data/` so the app starts quickly. If those files are missing, it automatically falls back to the `geonamescache` library.

## Data Flow Through the App

Uploaded files stay only in temporary browser session memory (`st.session_state`) and are never saved to a database or disk. Every upload goes through four steps in `src/core/`:

    1. validator.py   -> Checks file rules, strips personal info, and finds the right columns
    2. normaliser.py  -> Fixes +/- signs, removes card bill payments, and removes duplicate rows
    3. categoriser.py -> Sorts each purchase into 1 of 8 categories and matches refunds
    4. analytics.py   -> Calculates monthly averages, summary cards, and chart data


### 1. File Checks and Privacy Cleanup (`src/core/validator.py`)
* **File and Table Reading:** Accepts `.csv` and `.txt` files up to 10 MB each (rejects `.pdf` files). Automatically detects how columns are separated (comma, semicolon, tab, or `|`), skips extra statement text at the top of a file, and ignores blank summary rows at the bottom.
* **Automatic Privacy Cleanup:**
  * Removes sensitive or non-expense columns right away (card numbers, account numbers, SSNs, national IDs, names, addresses, emails, phone numbers, bank routing/IBAN/IFSC codes, check numbers, and running account balances).
  * Scans transaction descriptions and removes any hidden card numbers, bank codes, SSNs, emails, phone numbers, or account IDs while keeping merchant names and city locations.
* **Smart Column Matching:** Finds `Date`, `Description`, `BankCategory`, `TransactionType`, and `Amount` (or separate `Debit`/`Credit` and `DR`/`CR` columns) even when banks use different column names. Supports `DD/MM/YYYY` dates for non-US countries, global currency symbols, and negative numbers in parentheses like `($25.00)`.

### 2. Cleaning and Merging Files (`src/core/normaliser.py`)
* **Fixing +/- Signs:** Some banks export purchases as positive numbers and others export them as negative numbers. For single-amount columns, the app checks payment rows (like `Autopay` or `Payment Thank You`) or common sign patterns so purchases are always **positive** and refunds are always **negative**.
* **Removing Bill Payments and Duplicates:** Removes credit card bill payments, reward credits, and `$0` rows. Also removes duplicate transactions when uploaded files overlap, matching by date, merchant name, amount, and order.

### 3. Sorting into Categories (`src/core/categoriser.py`)
Each transaction is placed into one of 8 categories (`Travel & Vacation`, `Housing & Utilities`, `Groceries`, `Restaurants & Dining`, `Transportation`, `Subscriptions & Installments`, `Shopping`, `Fees & Misc`) in this order:

1. **Local Public Transit:** Spots local subway, bus, or train agencies when a merchant has 2 or more small fares (in the bottom 35% of spend) under Travel, Utilities, or Misc.
2. **Bank Category Label:** Uses the category already provided by your bank (via exact and close text matching). Generic `Shopping` labels can still be improved by the next two steps.
3. **Cross-Card Matching and Keywords:** If one card labels a merchant (for example, as `Groceries`), that same category is applied to that merchant on your other cards. Otherwise, the app checks common merchant keywords (such as `pharmacy`, `bakery`, or `airline`).
4. **Default Bucket:** Any remaining everyday card purchases default to `Shopping`.
5. **Card Fee Rescue:** Explicit card fees (annual, late, overdraft, or foreign transaction fees) are moved into `Fees & Misc`.
6. **Transportation Types:** Splits `Transportation` into `Rideshare`, `Gas & Car Insurance`, or `Public Transit`.
7. **Recurring Subscriptions:** Finds merchants charging the exact same amount in 2 or more separate months and moves generic `Shopping` items into `Subscriptions & Installments`.
8. **Out-of-Town Travel:** For uncategorised `Shopping` purchases with a city or country in the description, checks how far it is from your home city and moves purchases **100 km (~62 miles) or more** away into `Travel & Vacation`.
9. **Refund Matching:** Links every refund or return back to its matching purchase so both share the exact same category.

### 4. Dashboard Summary and Charts (`src/core/analytics.py`, `src/ui/page2_ledger.py`)
* **Accurate Monthly Averages:** A 1-year export downloaded mid-month (like Jan 15 to Jan 14) spans across 13 calendar months. When one of those end months only has 1 to 3 leftover transactions, the app divides by 12 months instead of 13 so your monthly average stays accurate, while still counting every transaction in your total spend.
* **Date Range Filter:** Filter any custom window (`YYYY/MM/DD`) to recalculate all numbers and charts on the fly.
* **Summary Cards:** Shows Total Net Spend, Core Monthly Average (excluding travel), Travel & Vacation total, and your Top 3 spending categories (excluding housing so rent does not hide everyday habits).
* **Visual Charts:** Includes a monthly net spend bar chart, a category share doughnut chart, and a Top 5 Merchants chart per card (with refunds subtracted).
* **Category Transaction Tables:** Expand any category to inspect individual transactions, color-coded by which card file they came from.
* **Anonymous Usage Counts (`src/app.py`):** Logs three basic page events (`app_opened`, `demo_ledger_viewed`, `real_ledger_generated`) via Umami without cookies or any financial or personal data.



--- 

## Validation and Rejection Rules

| Check | When It Triggers | Message Shown to User |
| :--- | :--- | :--- |
| **PDF File** | File ends with `.pdf` | File rejected: PDF statement files are not supported. Please upload a raw card transactions CSV or TXT file. |
| **Unsupported File Type** | File does not end with `.csv` or `.txt` | File rejected: Only CSV or TXT files are accepted. Please upload a raw card transactions CSV or TXT file. |
| **File Size** | File is larger than 10 MB | File rejected: File is too large (max 10 MB). Please upload a raw card transactions CSV or TXT file. |
| **Empty or Unreadable File** | 0 bytes, unsupported text encoding, or unreadable table | File rejected: The uploaded file is empty or unreadable. *(or could not be decoded / parse transaction rows)* |
| **Missing Columns** | Fewer than 3 usable columns remain, or `Date`, `Description`, or `Amount` cannot be found | File rejected: Invalid or missing transaction columns. *(or transaction details)* |
| **Invalid Dates** | No valid rows remain, or any date cell cannot be parsed | File rejected: No valid transaction rows found. *(or Invalid or missing transaction dates.)* |
| **Mixed Currencies** | Uploaded files contain more than one currency symbol or code | File rejected: Mixed currencies detected (...). Please upload a raw card transactions CSV or TXT file. |
| **Date Range Over 12 Months** | Earliest and latest transactions span more than 366 days | File rejected: Date window exceeds 12 months (maximum 12 months allowed). Please upload a raw card transactions CSV or TXT file. |
| **No Expense Rows** | Only `0.00` transactions remain across uploaded files | File rejected: No valid expense transactions found in the uploaded file. Please upload a raw card transactions CSV or TXT file. |

