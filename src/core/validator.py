import io
import re
import pandas as pd

standard_rejection_suffix = "Please upload a standard card transactions CSV."

pii_header_keywords = {
    "card number", "account number", "acct number", "acct no",
    "ssn", "social security", "full name", "customer name", "cardholder",
    "street address", "home address", "billing address", "zip", "postal",
    "email", "phone", "routing"
}

checking_header_keywords = {
    "running balance", "available balance", "check number", "check no",
    "slip number", "account type"
}

checking_text_pattern = re.compile(
    r"\b(?:direct deposit|payroll|salary|irs treas|tax refund|external transfer|"
    r"internal transfer|wire transfer|online banking transfer|from savings|"
    r"to checking|atm withdrawal|atm deposit|check #|mobile check deposit|"
    r"cashier check|zelle|venmo cashout|cash app cashout)\b",
    re.IGNORECASE,
)

pan_pattern = re.compile(r"(?:^|[\s,])(?:4\d{15}|5[1-5]\d{14}|3[47]\d{13}|6(?:011|5\d{2})\d{12})(?:$|[\s,])")
ssn_pattern = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
email_pattern = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+")

date_priority = ["transaction date", "trans date", "date", "post date", "posted date"]
description_aliases = {"description", "merchant", "merchant name", "payee", "original description", "memo"}
category_aliases = {"category", "bank category", "transaction category", "type"}
amount_aliases = {"amount", "transaction amount"}
debit_aliases = {"debit", "withdrawals", "charge"}
credit_aliases = {"credit", "deposits", "payment"}

def validate_uploaded_files(uploaded_files):
    """Validates uploaded CSV files for format, PII, checking/savings records, schema, and 12-month window."""
    parsed_dfs = []
    all_min_dates = []
    all_max_dates = []

    for f in uploaded_files:
        if not f.name.lower().endswith(".csv"):
            return False, f"Only CSV files are accepted. {standard_rejection_suffix}"

        if f.size > 10 * 1024 * 1024:
            return False, f"File rejected: File is too large. {standard_rejection_suffix}"

        raw_bytes = f.getvalue()
        if not raw_bytes or len(raw_bytes.strip()) == 0:
            return False, f"File rejected: The uploaded CSV file is empty or unreadable. {standard_rejection_suffix}"

        try:
            text_content = raw_bytes.decode("utf-8-sig")
        except UnicodeDecodeError:
            try:
                text_content = raw_bytes.decode("latin-1")
            except Exception:
                return False, f"File rejected: The uploaded CSV file is empty or unreadable. {standard_rejection_suffix}"

        try:
            df = pd.read_csv(io.StringIO(text_content))
        except Exception:
            return False, f"File rejected: The uploaded CSV file is empty or unreadable. {standard_rejection_suffix}"

        if df.empty or len(df) < 1:
            return False, f"File rejected: The uploaded CSV file is empty or unreadable. {standard_rejection_suffix}"

        cols_lower = {c.strip().lower(): c for c in df.columns}

        for col_l in cols_lower:
            if any(chk in col_l for chk in checking_header_keywords):
                return False, f"File rejected: Checking or savings account activity detected. {standard_rejection_suffix}"

        for col_l in cols_lower:
            if any(pii in col_l for pii in pii_header_keywords):
                return False, f"File rejected: Personal information or account details detected. {standard_rejection_suffix}"

        card_no_col = next((cols_lower[c] for c in cols_lower if c in {"card no", "card no."}), None)
        if card_no_col:
            card_vals = df[card_no_col].dropna().astype(str).str.strip()
            if not card_vals.empty and card_vals.str.len().max() > 4:
                return False, f"File rejected: Personal information or account details detected. {standard_rejection_suffix}"

        date_col = next((cols_lower[d] for d in date_priority if d in cols_lower), None)
        desc_col = next((cols_lower[c] for c in cols_lower if c in description_aliases), None)
        cat_col = next((cols_lower[c] for c in cols_lower if c in category_aliases), None)
        amt_col = next((cols_lower[c] for c in cols_lower if c in amount_aliases), None)
        debit_col = next((cols_lower[c] for c in cols_lower if c in debit_aliases), None)
        credit_col = next((cols_lower[c] for c in cols_lower if c in credit_aliases), None)

        if not date_col or not desc_col or (not amt_col and not (debit_col or credit_col)):
            return False, f"File rejected: Invalid or missing transaction details. {standard_rejection_suffix}"

        cell_values = df.astype(str).fillna("").values.flatten().tolist()
        sample_str = "\n".join(cell_values)
        if (
            pan_pattern.search(sample_str)
            or ssn_pattern.search(sample_str)
            or email_pattern.search(sample_str)
        ):
            return False, f"File rejected: Personal information or account details detected. {standard_rejection_suffix}"

        if checking_text_pattern.search(sample_str):
            return False, f"File rejected: Checking or savings account activity detected. {standard_rejection_suffix}"

        parsed_dates = pd.to_datetime(df[date_col], errors="coerce")
        if parsed_dates.isna().any():
            return False, f"File rejected: Invalid or missing transaction dates. {standard_rejection_suffix}"

        all_min_dates.append(parsed_dates.min())
        all_max_dates.append(parsed_dates.max())

        clean_df = pd.DataFrame()
        clean_df["Date"] = parsed_dates
        clean_df["Description"] = df[desc_col].astype(str).str.strip()
        clean_df["BankCategory"] = df[cat_col].fillna("").astype(str).str.strip() if cat_col else ""
        clean_df["SourceFile"] = f.name

        if amt_col:
            clean_df["RawAmount"] = pd.to_numeric(
                df[amt_col].astype(str).str.replace(r"[$,]", "", regex=True), errors="coerce"
            )
            clean_df["HasSplitCols"] = False
        else:
            debits = (
                pd.to_numeric(df[debit_col].astype(str).str.replace(r"[$,]", "", regex=True), errors="coerce").fillna(0.0)
                if debit_col
                else 0.0
            )
            credits = (
                pd.to_numeric(df[credit_col].astype(str).str.replace(r"[$,]", "", regex=True), errors="coerce").fillna(0.0)
                if credit_col
                else 0.0
            )
            clean_df["RawAmount"] = debits.abs() - credits.abs()
            clean_df["HasSplitCols"] = True

        if clean_df["RawAmount"].isna().all():
            return False, f"File rejected: Invalid or missing transaction details. {standard_rejection_suffix}"

        parsed_dfs.append(clean_df)

    global_min = min(all_min_dates)
    global_max = max(all_max_dates)
    if (global_max - global_min).days > 366:
        return (
            False,
            f"File rejected: Date window exceeds 12 months (maximum 12 months allowed). {standard_rejection_suffix}",
        )

    combined_check = pd.concat(parsed_dfs, ignore_index=True)
    if (combined_check["RawAmount"].fillna(0).abs() > 0).sum() == 0:
        return False, f"File rejected: No valid expense transactions found in the uploaded CSV. {standard_rejection_suffix}"

    return True, parsed_dfs
