# Personal Smart Expense Ledger

Personal Smart Expense Ledger is a browser-based Python application that combines transaction CSV exports from multiple credit and debit cards into one unified monthly net spend dashboard.

## Privacy and Data Handling

* The application collects no personal data and uses no external servers or databases.
* All uploaded CSV files stay inside browser session memory and clear automatically when the page refreshes or closes.
* Files containing personal identifiable information or checking and savings account records are rejected automatically upon upload.

## How to Use

1. **Prepare Card CSVs:** Open each credit or debit card portal, select transactions, choose a date range (up to 12 months), and download as a CSV file.
2. **Upload or Explore Demo:** Open the live web application, upload one or multiple card CSV files on Page 1, or click **Demo Expense Ledger** to explore a built-in sample dataset.
3. **Confirm Location and Trips:** Enter your home City and State on Page 2, specify any trip dates if applicable, and click **Generate Ledger**.
4. **Review Dashboard:** View total net spend, monthly routine averages, top spending categories, monthly spend pace, fixed versus variable spend, and expandable category breakdowns on Page 3.

## Category Structure

* **Non-Routine Spend:** Travel & Trips (trip date windows, out-of-town transit and attractions, and advance travel bookings).
* **Routine Day-to-Day Categories:**
  * Housing & Utilities (Housing, Utilities)
  * Groceries
  * Restaurants & Dining
  * Transportation (Public Transit, Rideshare, Car, Gas & Insurance)
  * Subscriptions & Installments (Subscriptions & Memberships, Installments & Interest)
  * Shopping, Entertainment & Health (Shopping, Entertainment, Health & Medical)
  * Fees & Misc

## Technical Architecture

The application runs entirely in the user's browser via WebAssembly (Stlite) with no backend server required.

### Repository Layout

```text
personal-smart-expense-ledger/
├── index.html                  # Browser entry point loading Stlite and Python modules
├── README.md                   # Documentation, validation rules, and user guide
├── requirements.txt            # Python package dependencies
└── src/
    ├── app.py                  # Main application router and session state manager
    ├── ui/
    │   ├── components.py       # Shared header, floating error modal, and dynamic copyright footer
    │   ├── page1_upload.py     # Page 1: Landing, privacy note, demo trigger, and CSV upload
    │   ├── page2_setup.py      # Page 2: Location, trip selection, and quick summary
    │   └── page3_ledger.py     # Page 3: KPIs, monthly spend, fixed vs. variable, and category charts
    └── core/
        ├── validator.py        # Upload validation checks and rejection rules
        ├── normaliser.py       # Sign polarity standardisation, payment filtering, and refund netting
        ├── categoriser.py      # Recurrence detection, trip inference, and category mapping
        ├── analytics.py        # Dashboard KPI and chart aggregations
        └── sample_data.py      # Built-in dataset for Demo Expense Ledger
```

### Core Processing Modules

* **`src/core/validator.py`**: Enforces pre-ingestion security and schema checks before any transactions enter session state.
* **`src/core/normaliser.py`**: Auto-detects debit/credit sign polarities per file, excludes card bill payments and reward redemptions, deduplicates overlapping file exports, and nets merchant refunds against purchases.
* **`src/core/categoriser.py`**: Applies a case-insensitive priority waterfall: detects recurring monthly bills, identifies out-of-town trips using home State transit rules and user trip dates, and maps remaining items to bank-standard categories using keyword and fuzzy string matching.
* **`src/core/analytics.py`**: Computes top-level KPIs, monthly spend totals, fixed versus variable spend splits, and expandable category summaries.

## Validation and Rejection Rules

Every uploaded file passes through the following checks before processing:

| Check | What Triggers a Rejection | Popup Message |
| :--- | :--- | :--- |
| **File Type** | Anything other than `.csv` | Only CSV files are accepted. Please upload a standard card transactions CSV. |
| **Empty or Corrupt File** | Blank file, unreadable text, or no transaction rows | File rejected: The uploaded CSV file is empty or unreadable. Please upload a standard card transactions CSV. |
| **File Size** | Larger than 10 MB | File rejected: File is too large. Please upload a standard card transactions CSV. |
| **Personal Information (PII)** | Card numbers, account numbers, SSNs, names, emails, phone numbers, or street addresses | File rejected: Personal information or account details detected. Please upload a standard card transactions CSV. |
| **Checking or Savings Accounts** | Running Balance, Check Number, Direct Deposit, Payroll, Zelle, Wire Transfer, ATM Withdrawal | File rejected: Checking or savings account activity detected. Please upload a standard card transactions CSV. |
| **Missing or Invalid Columns** | Missing core transaction fields (Date, Description/Merchant, or Amount) | File rejected: Invalid or missing transaction details. Please upload a standard card transactions CSV. |
| **Invalid Dates** | Blank or unreadable dates | File rejected: Invalid or missing transaction dates. Please upload a standard card transactions CSV. |
| **Date Window > 12 Months** | Earliest to latest transaction spans more than 12 months (366 days) | File rejected: Date window exceeds 12 months (maximum 12 months allowed). Please upload a standard card transactions CSV. |
| **No Expenses Found** | File only contains card payments or `$0.00` rows | File rejected: No valid expense transactions found in the uploaded CSV. Please upload a standard card transactions CSV. |

---

&copy; Madhurima Nath. All rights reserved.
