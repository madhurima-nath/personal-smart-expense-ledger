# Personal Smart Expense Ledger

**[Launch Live App](https://personal-smart-expense-ledger.streamlit.app/)**

Combine CSV exports from multiple credit and debit cards into one clean monthly net spend dashboard.

## Privacy & Security

* **No Data Stored:** Uploaded CSV files live strictly in temporary session memory and clear automatically when you click **Clear**, **Start Over**, or refresh/close your browser tab.
* **No Accounts or Databases:** No sign-up required, and your financial data is never written to disk or stored.
* **Automatic PII Guard:** Files containing account numbers, SSNs, emails, phone numbers, street addresses, or checking/savings records are rejected automatically upon upload.

## How to Use

1. **Select Location & Upload CSVs:** Choose your home **Country** (and **State** for the US) and **City**, then upload one or more credit/debit card `.csv` files (up to 12 months, 10 MB max per file)—or click **Demo Expense Ledger** to explore sample data immediately.
2. **Confirm Currency & Date Range:** Amounts are formatted automatically in your selected country's currency without exchange-rate conversion. Review your detected date range and click **Generate Ledger**.
3. **Explore Your Dashboard:** Inspect your total net spend, core monthly average, top 3 spending categories, monthly spend pace, fixed vs. variable split, and expandable category tables color-coded by card.

---

For technical architecture, local setup, and validation rules, see [technical_architecture.md](./technical_architecture.md).

&copy; Madhurima Nath. All rights reserved.
