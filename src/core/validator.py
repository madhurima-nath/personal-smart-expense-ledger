import csv
import gc
import io
import re
import pandas as pd

standard_rejection_suffix = "Please upload a raw card transactions CSV or Excel (.xls/.xlsx) file."

# Columns to drop automatically (instead of rejecting the file)
drop_header_keywords = {
    "card number", "card no", "account number", "acct number", "acct no", "a/c no",
    "ssn", "social security", "aadhaar", "nin", "sin", "tfn", "passport",
    "full name", "customer name", "cardholder", "account holder",
    "street address", "home address", "billing address", "zip", "postal",
    "email", "phone", "mobile", "routing", "iban", "sort code", "bsb", "ifsc",
    "cust no", "customer id", "cif", "running balance", "available balance",
    "opening balance", "closing balance", "ledger balance", "check number", "check no",
}

# Global embedded identifier patterns to scrub from Description while keeping merchant & rail names intact
_desc_scrub_patterns = [
    # Account / Customer / CIF / IBAN / IFSC / Routing / Sort Code / BSB tags + numbers
    re.compile(
        r"\b(?:a/?c|acct|account|cust(?:omer)?|cif|iban|ifsc|routing|sort\s*code|bsb|swift|bic)"
        r"(?:\s*(?:no|num|number|id|#|:|-))*\s*[:#\-]?\s*[a-z0-9\-]{4,}\b",
        re.IGNORECASE,
    ),
    # Standalone IBANs (e.g., GB29NWBK60161331926819, DE89370400440532013000)
    re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b"),
    # Standalone Indian IFSC codes (4 letters + 0 + 6 alphanumeric)
    re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b"),
    # US SSNs
    re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
    # Email addresses
    re.compile(r"\b[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+\b"),
    # International / local phone numbers (10+ digits with optional country code/separators)
    re.compile(r"(?<!\d)(?:\+?\d{1,3}[\s\-.]?)?\(?\d{3,5}\)?[\s\-.]?\d{3,5}[\s\-.]?\d{3,5}(?!\d)"),
]

_pan_candidate_re = re.compile(r"(?<!\d)(?:4\d{15}|5[1-5]\d{14}|3[47]\d{13}|6(?:011|5\d{2})\d{12})(?!\d)")

_currency_codes = [
    "USD", "EUR", "GBP", "CAD", "AUD", "INR", "JPY", "SGD", "NZD", "CHF", "SEK", "NOK", "DKK", "HKD", "MXN", "BRL"
]

_header_keywords = (
    "date", "description", "merchant", "payee", "particulars", "narrative", "details",
    "amount", "debit", "credit", "withdrawal", "deposit", "value"
)

def _passes_luhn(number_str: str) -> bool:
    """Validates whether a digit string is a real card PAN via Luhn checksum."""
    digits = [int(d) for d in number_str if d.isdigit()]
    if len(digits) < 13:
        return False
    checksum = 0
    for i, d in enumerate(reversed(digits)):
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        checksum += d
    return checksum % 10 == 0

def _scrub_description(desc: str) -> str:
    """Masks embedded account/customer/PII identifiers while preserving merchant names, rails (UPI/ACH), and locations."""
    if not desc:
        return ""
    text = str(desc)

    for pat in _desc_scrub_patterns:
        text = pat.sub(" ", text)

    def _mask_pan(match):
        val = match.group(0)
        return " " if _passes_luhn(val) else val

    text = _pan_candidate_re.sub(_mask_pan, text)

    text = re.sub(r"[/|]+\s*[/|]+", "/", text)
    text = re.sub(r"\s+", " ", text).strip(" /-|:,")
    return text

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

def _detect_delimiter(lines: list[str]) -> str:
    """Sniffs delimiter for CSV files."""
    sample = "\n".join(lines[:15])
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
        return dialect.delimiter
    except csv.Error:
        return ","

def _find_header_row(rows_as_cells: list[list[str]]) -> int | None:
    """Finds the index of the transaction header row within the first 30 rows, or None if not found."""
    for idx, cells in enumerate(rows_as_cells[:30]):
        cleaned = [c.strip().strip('"').strip("'").lower() for c in cells if c is not None]
        if len(cleaned) < 3:
            continue
        has_date = any("date" in c for c in cleaned)
        matches = sum(1 for c in cleaned if any(kw in c for kw in _header_keywords))
        if has_date and matches >= 2:
            return idx
    return None

def _read_transaction_table(text_content: str) -> pd.DataFrame:
    """Skips top statement metadata blocks, locates the transaction header row, and parses CSV."""
    lines = [ln for ln in text_content.splitlines() if ln.strip()]
    if not lines:
        return pd.DataFrame()

    sep = _detect_delimiter(lines)
    rows_as_cells = [line.split(sep) for line in lines[:30]]
    header_idx = _find_header_row(rows_as_cells)
    if header_idx is None:
        header_idx = 0

    sliced_text = "\n".join(lines[header_idx:])
    return pd.read_csv(io.StringIO(sliced_text), sep=sep, on_bad_lines="skip")

def _read_excel_table(raw_bytes: bytes, fname_lower: str) -> pd.DataFrame:
    """Scans all sheets by cell content (ignoring tab names) and combines every sheet with a transaction table."""
    engine = "xlrd" if fname_lower.endswith(".xls") else "openpyxl"
    excel_file = pd.ExcelFile(io.BytesIO(raw_bytes), engine=engine)
    valid_tables = []

    for sheet_idx in range(len(excel_file.sheet_names)):
        preview_df = pd.read_excel(excel_file, sheet_name=sheet_idx, header=None, nrows=30)
        if preview_df.empty:
            continue

        rows_as_cells = [
            [str(val) if pd.notna(val) else "" for val in row]
            for row in preview_df.values.tolist()
        ]
        header_idx = _find_header_row(rows_as_cells)
        if header_idx is not None:
            sheet_df = pd.read_excel(excel_file, sheet_name=sheet_idx, header=header_idx).dropna(how="all")
            if not sheet_df.empty:
                valid_tables.append(sheet_df)

    if not valid_tables:
        return pd.DataFrame()
    if len(valid_tables) == 1:
        return valid_tables[0]
    return pd.concat(valid_tables, ignore_index=True)

def _drop_sensitive_and_balance_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Drops PII, account identifier, and running/statement balance columns while keeping core transaction columns."""
    keep_cols = []
    for col in df.columns:
        col_l = re.sub(r"[^a-z0-9/\s]", " ", str(col).strip().lower()).strip()
        if any(kw in col_l for kw in drop_header_keywords):
            continue
        keep_cols.append(col)
    return df[keep_cols]

def _pick_settled_date_column(df: pd.DataFrame, norm: dict, dayfirst: bool = False):
    """Uses the single date column if only one exists; if multiple exist, picks the one with later settled dates."""
    date_candidates = [col for col, clean_name in norm.items() if re.search(r"\bdate\b", clean_name)]

    if not date_candidates:
        for col in df.columns:
            parsed = pd.to_datetime(df[col], format="mixed", dayfirst=dayfirst, errors="coerce")
            if parsed.notna().mean() >= 0.8:
                date_candidates.append(col)

    if not date_candidates:
        return None
    if len(date_candidates) == 1:
        return date_candidates[0]

    parsed_map = {
        col: pd.to_datetime(df[col], format="mixed", dayfirst=dayfirst, errors="coerce")
        for col in date_candidates
    }
    best_col = date_candidates[0]
    for col in date_candidates[1:]:
        s_best = parsed_map[best_col]
        s_curr = parsed_map[col]
        both_valid = s_best.notna() & s_curr.notna()
        if both_valid.any():
            later_count = (s_curr[both_valid] > s_best[both_valid]).sum()
            earlier_count = (s_curr[both_valid] < s_best[both_valid]).sum()
            if later_count > earlier_count:
                best_col = col
    return best_col

def _resolve_columns(df: pd.DataFrame, dayfirst: bool = False):
    """Flexibly detects Date (settled date when multiple exist), Description, Category, Type, Amount, Debit, Credit, and DR/CR."""
    cols = list(df.columns)
    norm = {c: re.sub(r"[^a-z0-9\s]", " ", str(c).lower()).strip() for c in cols}

    def pick_by_patterns(patterns, exclude=None):
        exclude = exclude or set()
        for pat in patterns:
            for col, clean_name in norm.items():
                if col not in exclude and re.search(pat, clean_name):
                    return col
        return None

    date_col = _pick_settled_date_column(df, norm, dayfirst=dayfirst)
    desc_col = pick_by_patterns([
        r"\b(?:original\s*)?description\b",
        r"\bmerchant(?:\s*name)?\b",
        r"\bpayee\b",
        r"\b(?:memo|details|narrative|particulars|remarks)\b",
    ], exclude={date_col})
    cat_col = pick_by_patterns([
        r"\b(?:bank\s*|transaction\s*)?category\b",
    ], exclude={date_col, desc_col})
    type_col = pick_by_patterns([
        r"\b(?:transaction\s*)?type\b",
    ], exclude={date_col, desc_col, cat_col})
    amt_col = pick_by_patterns([
        r"\b(?:transaction\s*)?(?:amount|amt)\b",
        r"\b(?:charge\s*amount|billed\s*amount|value)\b",
    ], exclude={date_col, desc_col, cat_col, type_col})

    used = {date_col, desc_col, cat_col, type_col, amt_col}
    debit_col = pick_by_patterns([r"\b(?:debit|withdrawal|charge|outflow|spent|paid\s*out|dr)s?\b"], exclude=used)
    credit_col = pick_by_patterns([r"\b(?:credit|deposit|payment|inflow|received|paid\s*in|cr)s?\b"], exclude=used | {debit_col})

    drcr_col = pick_by_patterns(
        [r"\b(?:dr\s*cr|debit\s*credit|indicator|sign)\b"],
        exclude=used | {debit_col, credit_col},
    )

    if not amt_col and not (debit_col or credit_col):
        for col in cols:
            if col in {date_col, desc_col, cat_col, type_col, drcr_col}:
                continue
            nums = _parse_currency_series(df[col])
            if nums.notna().mean() >= 0.8:
                amt_col = col
                break

    return date_col, desc_col, cat_col, type_col, amt_col, debit_col, credit_col, drcr_col

def validate_uploaded_files(uploaded_files, dayfirst: bool = False):
    """Validates CSV and Excel files, strips PII/statement metadata, scrubs line items, and extracts core ledger columns."""
    parsed_dfs = []
    all_min_dates = []
    all_max_dates = []
    detected_currencies = set()

    for f in uploaded_files:
        fname_lower = f.name.lower()
        if fname_lower.endswith(".pdf"):
            return False, f"File rejected: PDF statement files are not supported. {standard_rejection_suffix}"

        if not fname_lower.endswith((".csv", ".xls", ".xlsx")):
            return False, f"File rejected: Only CSV and Excel (.xls, .xlsx) files are accepted. {standard_rejection_suffix}"

        if f.size > 10 * 1024 * 1024:
            return False, f"File rejected: File is too large (max 10 MB). {standard_rejection_suffix}"

        raw_bytes = f.getvalue()
        if not raw_bytes or len(raw_bytes.strip()) == 0:
            return False, f"File rejected: The uploaded file is empty or unreadable. {standard_rejection_suffix}"

        try:
            if fname_lower.endswith((".xls", ".xlsx")):
                df = _read_excel_table(raw_bytes, fname_lower)
            else:
                try:
                    text_content = raw_bytes.decode("utf-8-sig")
                except UnicodeDecodeError:
                    try:
                        text_content = raw_bytes.decode("latin-1")
                    except Exception:
                        return False, f"File rejected: The uploaded file could not be decoded. {standard_rejection_suffix}"
                df = _read_transaction_table(text_content)
        except Exception:
            return False, f"File rejected: Could not parse transaction rows. {standard_rejection_suffix}"
        finally:
            del raw_bytes

        df = df.dropna(how="all")
        df = _drop_sensitive_and_balance_columns(df)

        if df.empty or len(df.columns) < 3:
            return False, f"File rejected: Invalid or missing transaction columns. {standard_rejection_suffix}"

        date_col, desc_col, cat_col, type_col, amt_col, debit_col, credit_col, drcr_col = _resolve_columns(
            df, dayfirst=dayfirst
        )

        if not date_col or not desc_col or (not amt_col and not (debit_col or credit_col)):
            return False, f"File rejected: Invalid or missing transaction details. {standard_rejection_suffix}"

        df = df[df[date_col].notna() & (df[date_col].astype(str).str.strip() != "")].copy()
        if df.empty:
            return False, f"File rejected: No valid transaction rows found. {standard_rejection_suffix}"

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
        clean_df["Description"] = df[desc_col].fillna("").astype(str).map(_scrub_description)
        clean_df["BankCategory"] = df[cat_col].fillna("").astype(str).str.strip() if cat_col else ""
        clean_df["TransactionType"] = df[type_col].fillna("").astype(str).str.strip() if type_col else ""
        clean_df["SourceFile"] = f.name
        clean_df["DetectedCurrency"] = file_currency

        if debit_col or credit_col:
            debits = _parse_currency_series(df[debit_col]).fillna(0.0) if debit_col else pd.Series(0.0, index=df.index)
            credits = _parse_currency_series(df[credit_col]).fillna(0.0) if credit_col else pd.Series(0.0, index=df.index)
            clean_df["RawAmount"] = debits.abs() - credits.abs()
            clean_df["HasSplitCols"] = True
        else:
            raw_amt = _parse_currency_series(df[amt_col])
            if drcr_col:
                flags = df[drcr_col].fillna("").astype(str).str.strip().str.upper()
                is_cr = flags.isin({"CR", "CREDIT", "C", "+"})
                is_dr = flags.isin({"DR", "DEBIT", "D", "-"})
                raw_amt = raw_amt.abs().where(~is_cr, -raw_amt.abs()).where(is_cr | is_dr, raw_amt)
                clean_df["HasSplitCols"] = True
            else:
                clean_df["HasSplitCols"] = False
            clean_df["RawAmount"] = raw_amt

        if clean_df["RawAmount"].isna().all():
            return False, f"File rejected: Invalid or missing transaction details. {standard_rejection_suffix}"

        parsed_dfs.append(clean_df)
        gc.collect()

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
        return False, f"File rejected: No valid expense transactions found in the uploaded file. {standard_rejection_suffix}"

    return True, parsed_dfs
