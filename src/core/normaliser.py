import re
import pandas as pd

payment_exclusion_pattern = re.compile(
    r"\b(?:autopay|automatic payment|ach deposit|ach payment|directpay|"
    r"payment\s*[-–—]?\s*thank\s*you|online payment|bill payment|credit card payment|"
    r"mobile payment|electronic payment|daily cash adjustment|"
    r"cashback redemption|reward redemption)\b",
    re.IGNORECASE,
)

payment_types = {"payment", "bill payment", "autopay"}


def normalise_ledgers(raw_dfs: list) -> pd.DataFrame:
    """Standardises sign polarity across multiple card CSVs, removes card payments, and deduplicates overlaps."""
    normalised_list = []

    for df in raw_dfs:
        temp = df.copy()
        temp["Date"] = pd.to_datetime(temp["Date"], format="mixed")
        temp["RawAmount"] = pd.to_numeric(temp["RawAmount"], errors="coerce").fillna(0.0)
        temp["Description"] = temp["Description"].fillna("").astype(str).str.replace(r"\s+", " ", regex=True).str.strip()

        type_series = (
            temp["TransactionType"].fillna("").astype(str).str.strip().str.lower()
            if "TransactionType" in temp.columns
            else pd.Series("", index=temp.index)
        )
        is_payment = temp["Description"].str.contains(payment_exclusion_pattern, na=False) | type_series.isin(payment_types)

        if not temp["HasSplitCols"].iloc[0]:
            payment_rows = temp[is_payment & (temp["RawAmount"].abs() > 0.001)]
            if not payment_rows.empty:
                # Payments reduce balance, so they should have the opposite sign of purchases
                temp["Amount"] = -temp["RawAmount"] if payment_rows["RawAmount"].mean() > 0 else temp["RawAmount"]
            else:
                neg_count = (temp["RawAmount"] < 0).sum()
                pos_count = (temp["RawAmount"] > 0).sum()
                temp["Amount"] = -temp["RawAmount"] if neg_count > pos_count else temp["RawAmount"]
        else:
            temp["Amount"] = temp["RawAmount"]

        temp = temp[~is_payment]
        temp = temp[temp["Amount"].abs() > 0.001]

        if "BankCategory" not in temp.columns:
            temp["BankCategory"] = ""
        else:
            temp["BankCategory"] = temp["BankCategory"].fillna("").astype(str).str.strip()

        normalised_list.append(temp[["Date", "Description", "BankCategory", "Amount", "SourceFile"]])

    if not normalised_list:
        return pd.DataFrame(columns=["Date", "Description", "BankCategory", "Amount", "SourceFile"])

    combined = pd.concat(normalised_list, ignore_index=True)

    combined["NormDate"] = combined["Date"].dt.normalize()
    combined["NormDesc"] = combined["Description"].str.lower().str.replace(r"[^a-z0-9]", "", regex=True)
    combined["NormAmt"] = combined["Amount"].round(2)
    combined["OccurrenceRank"] = combined.groupby(["SourceFile", "NormDate", "NormDesc", "NormAmt"]).cumcount()
    combined = combined.drop_duplicates(subset=["NormDate", "NormDesc", "NormAmt", "OccurrenceRank"])

    return (
        combined.drop(columns=["NormDate", "NormDesc", "NormAmt", "OccurrenceRank"])
        .sort_values("Date")
        .reset_index(drop=True)
    )
