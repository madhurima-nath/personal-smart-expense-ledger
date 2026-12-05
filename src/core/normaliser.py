import re
import pandas as pd

payment_exclusion_pattern = re.compile(
    r"\b(?:autopay|automatic payment|ach deposit|ach payment|directpay|"
    r"payment thank you|online payment|bill payment|credit card payment|"
    r"daily cash adjustment|cashback redemption|reward redemption)\b",
    re.IGNORECASE,
)

def normalise_ledgers(raw_dfs: list) -> pd.DataFrame:
    """Standardises sign polarity across multiple card CSVs, removes card payments, and deduplicates overlaps."""
    normalised_list = []

    for df in raw_dfs:
        temp = df.copy()
        temp["RawAmount"] = temp["RawAmount"].fillna(0.0)

        if not temp["HasSplitCols"].iloc[0]:
            payment_rows = temp[temp["Description"].str.contains(payment_exclusion_pattern, na=False)]
            if not payment_rows.empty:
                if payment_rows["RawAmount"].mean() > 0:
                    temp["Amount"] = -temp["RawAmount"]
                else:
                    temp["Amount"] = temp["RawAmount"]
            else:
                neg_count = (temp["RawAmount"] < 0).sum()
                pos_count = (temp["RawAmount"] > 0).sum()
                temp["Amount"] = -temp["RawAmount"] if neg_count > pos_count else temp["RawAmount"]
        else:
            temp["Amount"] = temp["RawAmount"]

        temp = temp[~temp["Description"].str.contains(payment_exclusion_pattern, na=False)]
        temp = temp[temp["Amount"].abs() > 0.001]
        if "BankCategory" not in temp.columns:
            temp["BankCategory"] = ""
        normalised_list.append(temp[["Date", "Description", "BankCategory", "Amount", "SourceFile"]])

    combined = pd.concat(normalised_list, ignore_index=True)

    combined["NormDesc"] = combined["Description"].str.lower().str.replace(r"[^a-z0-9]", "", regex=True)
    combined["OccurrenceRank"] = combined.groupby(["SourceFile", "Date", "NormDesc", "Amount"]).cumcount()
    combined = combined.drop_duplicates(subset=["Date", "NormDesc", "Amount", "OccurrenceRank"])

    return combined.drop(columns=["NormDesc", "OccurrenceRank"]).sort_values("Date").reset_index(drop=True)
