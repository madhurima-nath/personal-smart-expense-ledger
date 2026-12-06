import io
import re
import pandas as pd

standard_rejection_suffix = "Please upload a standard card transactions CSV."

pii_header_keywords = {
    "card number", "account number", "acct number", "acct no",
    "ssn", "social security", "full name", "customer name", "cardholder",
    "street address", "home address", "billing address", "zip", "postal",
    "email", "phone", "routing", "iban", "sort code", "bsb"
}

checking_header_keywords = {
    "running balance", "available balance", "check number", "check no",
    "slip number", "account type"
}

checking_text_pattern = re.compile(
    r"\b(?:direct deposit|payroll|salary|irs treas|tax refund|external transfer|"
    r"internal transfer|wire transfer|online banking transfer|from savings|"
    r"to checking|atm withdrawal|atm deposit|check #|mobile check deposit|"
    r"cashier check|zelle|venmo cashout|cash app cashout|faster payments|bacs|sepa transfer|upi)\b",
    re.IGNORECASE,
)

pan_pattern = re.compile(r"(?:^|[\s,])(?:4\d{15}|5[1-5]\d{14}|3[47]\d{13}|6(?:011|5\d{2})\d{12})(?:$|[\s,])")
ssn_pattern = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
email_pattern = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+")

_currency_codes = [
    "USD", "EUR", "GBP", "CAD", "AUD", "INR", "JPY", "SGD", "NZD", "CHF", "SEK", "NOK", "DKK", "HKD", "MXN", "BRL"
]


def _detect_currency_from_csv(header_text: str, sample_cells: str) -> str:
    """Detects ISO currency code from column headers or currency symbols in amount cells."""
    hdr_upper = header_text.upper()
    for code in _currency_codes:
        if re.search(rf"\b{code}\b", hdr_upper):
            return code
    if "₹" in sample_cells:
        return "INR"
    if "£" in sample_cells:
        return "GBP"
    if "€" in sample_cells:
        return "EUR"
    if "¥" in sample_cells:
        return "JPY"
    if "CA$" in sample_cells or "C$" in sample_cells:
        return "CAD"
    if "A$" in sample_cells:
        return "AUD"
    if "$" in sample_cells:
        return "USD"
    return ""


def _parse_currency_series(series: pd.Series) -> pd.Series:
    """Parses currency strings across global symbols/codes and accounting parentheses like '($25.00)'."""
    s = series.astype(str).str.strip()
    is_paren_neg = s.str.startswith("(") & s.str.endswith(")")
    cleaned = s.str.replace(r"(?:CA\$|A\$|S\$|HK\$|NZ\$|[$€£₹¥,\s()]|\b[A-Z]{3}\b)", "", regex=True)
    nums = pd.to_numeric(cleaned, errors="coerce")
    return nums.where(~is_paren_neg, -nums.abs())


def _resolve_columns(df: pd.DataFrame, dayfirst: bool = False):
    """Flexibly detects Date, Description, Category, Type, Amount, Debit, and Credit columns."""
    cols = list(df.columns)
    norm = {c: re.sub(r"[^a-z0-9\s]", " ", c.lower()).strip() for c in cols}

    def pick_by_patterns(patterns):
        for pat in patterns:
            for col, clean_name in norm.items():
                if re.search(pat, clean_name):
                    return col
        return None

    date_col = pick_by_patterns([
        r"\b(?:transaction|trans)\s*date\b",
        r"\b(?:post|posted|posting)\s*date\b",
        r"\bdate\b",
    ])
    desc_col = pick_by_patterns([
        r"\b(?:original\s*)?description\b",
        r"\bmerchant(?:\s*name)?\b",
        r"\bpayee\b",
        r"\b(?:memo|details|narrative|particulars)\b",
    ])
    cat_col = pick_by_patterns([
        r"\b(?:bank\s*|transaction\s*)?category\b",
        r"\btype\b",
    ])
    type_col = pick_by_patterns([r"\b(?:transaction\s*)?type\b"])
    amt_col = pick_by_patterns([
        r"\b(?:transaction\s*)?(?:amount|amt)\b",
        r"\b(?:charge\s*amount|billed\s*amount|value)\b",
    ])
    debit_col = pick_by_patterns([r"\b(?:debit|withdrawal|charge|outflow|spent|paid\s*out)s?\b"])
    credit_col = pick_by_patterns([r"\b(?:credit|deposit|payment|inflow|received|paid\s*in)s?\b"])

    if not date_col:
        for col in cols:
            parsed = pd.to_datetime(df[col], format="mixed", dayfirst=dayfirst, errors="coerce")
            if parsed.notna().mean() >= 0.8:
                date_col = col
                break

    if not amt_col and not (debit_col or credit_col):
        for col in cols:
            if col in {date_col, desc_col, cat_col, type_col}:
                continue
            nums = _parse_currency_series(df[col])
            if nums.notna().mean() >= 0.8:
                amt_col = col
                break

    return date_col, desc_col, cat_col, type_col, amt_col, debit_col, credit_col

def validate_uploaded_files(uploaded_files, dayfirst: bool = False):
    """Validates uploaded CSV files for format, PII, checking/savings records, currency consistency, and 12-month window."""
    parsed_dfs = []
    all_min_dates = []
    all_max_dates = []
    detected_currencies = set()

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

        df = df.dropna(how="all")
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

        date_col, desc_col, cat_col, type_col, amt_col, debit_col, credit_col = _resolve_columns(df, dayfirst=dayfirst)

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

        parsed_dates = pd.to_datetime(df[date_col], format="mixed", dayfirst=dayfirst, errors="coerce")
        if parsed_dates.isna().any():
            return False, f"File rejected: Invalid or missing transaction dates. {standard_rejection_suffix}"

        all_min_dates.append(parsed_dates.min())
        all_max_dates.append(parsed_dates.max())

        amt_cols = [c for c in [amt_col, debit_col, credit_col] if c]
        amt_cols_text = " ".join(str(c) for c in amt_cols)
        amt_sample = "\n".join(
            str(val) for col in amt_cols for val in df[col].fillna("").astype(str).tolist()
        )


        file_currency = _detect_currency_from_csv(amt_cols_text, amt_sample)
        if file_currency:
            detected_currencies.add(file_currency)

        clean_df = pd.DataFrame()
        clean_df["Date"] = parsed_dates
        clean_df["Description"] = df[desc_col].fillna("").astype(str).str.strip()
        clean_df["BankCategory"] = df[cat_col].fillna("").astype(str).str.strip() if cat_col else ""
        clean_df["TransactionType"] = df[type_col].fillna("").astype(str).str.strip() if type_col else ""
        clean_df["SourceFile"] = f.name
        clean_df["DetectedCurrency"] = file_currency

        if amt_col:
            clean_df["RawAmount"] = _parse_currency_series(df[amt_col])
            clean_df["HasSplitCols"] = False
        else:
            debits = _parse_currency_series(df[debit_col]).fillna(0.0) if debit_col else 0.0
            credits = _parse_currency_series(df[credit_col]).fillna(0.0) if credit_col else 0.0
            clean_df["RawAmount"] = debits.abs() - credits.abs()
            clean_df["HasSplitCols"] = True

        if clean_df["RawAmount"].isna().all():
            return False, f"File rejected: Invalid or missing transaction details. {standard_rejection_suffix}"

        parsed_dfs.append(clean_df)

    if len(detected_currencies) > 1:
        currencies_str = ", ".join(sorted(detected_currencies))
        return (
            False,
            f"File rejected: Mixed currencies detected ({currencies_str}). {standard_rejection_suffix}",
        )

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
