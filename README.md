# Personal Smart Expense Ledger

**[Launch Live App](https://personal-smart-expense-ledger.streamlit.app/)**

Combine CSV and Excel exports from multiple credit and debit cards into one clean monthly net spend dashboard.

## Privacy & Security

* **No Data Stored:** Uploaded files live strictly in temporary browser session memory and clear automatically after **5 minutes of inactivity**, when you click **Clear**, **Start Over**, or **Home**, or when you refresh/close your browser tab.
* **No Accounts or Databases:** No sign-up required, and your financial data is never written to disk or stored anywhere.
* **Automatic Privacy Cleanup:** Sensitive personal and account columns (such as card numbers, account numbers, SSNs, addresses, and running balances) are removed automatically during upload, and formatted PDFs or unsupported files are rejected right away.

## How to Use

1. **Select Location & Upload Files:** Choose your home Country (and State for the US) and City, then upload one or more credit/debit card `.csv`, `.xls`, or `.xlsx` files (up to 12 months combined, 10 MB max per file). You can also click **Demo Expense Ledger** to explore sample data in one click.
2. **Confirm Currency & Date Range:** Amounts are formatted automatically in your selected country's currency without exchange-rate conversion. Review your detected date range and click **Generate Ledger**.
3. **Explore, Filter & Export Your Dashboard:** Inspect your total net spend, core monthly average (excluding travel), top 3 spending categories, monthly spend chart, category share, Top 5 Merchants per card, and expandable category tables color-coded by card. Use the **From / To** (`YYYY/MM/DD`) filter anytime to narrow down a specific date window, and download your **Summary Report (.pdf)** or **All Transactions (.xlsx)** anytime from the top bar.

---

For technical architecture, local setup, and validation rules, see [technical_architecture.md](./technical_architecture.md).

&copy; Madhurima Nath. All rights reserved.
