import re
import pandas as pd
from rapidfuzz import fuzz

travel_merchants = [
    "delta air", "united air", "american air", "jetblue", "southwest",
    "chase travel", "booking.com", "expedia", "airbnb", "marriott", "hilton",
    "hyatt", "gateway arch", "lax flyaway"
]

metro_transit_by_state = {
    "new york": ["omny", "mta", "nyct", "path", "metro-north", "lirr"],
    "new jersey": ["omny", "mta", "path", "nj transit"],
    "california": ["clipper", "bart", "muni", "la metro", "flyaway"],
    "illinois": ["cta", "ventra", "metra"],
    "indiana": ["northern indiana commuter", "south shore line"],
    "district of columbia": ["smartrip", "wmata"],
    "massachusetts": ["mbta", "charliecard"],
}

category_keywords = {
    ("Housing & Utilities", "Housing"): [
        "rent", "apartment", "mortgage", "lemonade ins", "renters ins"
    ],
    ("Housing & Utilities", "Utilities"): [
        "verizon", "at&t", "t-mobile", "comcast", "xfinity", "con edison",
        "electric", "water bill", "gas utility", "spectrum"
    ],
    ("Groceries", "Groceries"): [
        "trader joe", "whole foods", "weee inc", "shoprite", "h mart", "target",
        "katagiri", "ittadi", "harney & sons", "astor wines", "cho wine",
        "kroger", "wegmans", "aldi"
    ],
    ("Restaurants & Dining", "Restaurants & Dining"): [
        "restaurant", "cafe", "coffee", "starbucks", "bakery", "uber eats",
        "doordash", "seamless", "grubhub", "chipotle", "sweetgreen", "bistro",
        "diner", "pizza"
    ],
    ("Transportation", "Public Transit"): [
        "omny", "mta", "path", "metro-north", "lirr", "nj transit", "bart",
        "cta", "wmata", "mbta", "subway"
    ],
    ("Transportation", "Rideshare"): [
        "uber trip", "uber *trip", "lyft"
    ],
    ("Transportation", "Car, Gas & Insurance"): [
        "shell", "exxon", "chevron", "bp ", "sunoco", "geico", "progressive",
        "state farm", "parking", "ezpass"
    ],
    ("Subscriptions & Installments", "Subscriptions & Memberships"): [
        "netflix", "spotify", "hulu", "https://apple.com", "apple services",
        "viki", "bite toothpaste", "dollar shave", "naked nutrition", "dropps",
        "equinox", "planet fitness", "crunch", "gym", "martial arts",
        "uber one", "dashpass"
    ],
    ("Subscriptions & Installments", "Installments & Interest"): [
        "affirm", "klarna", "afterpay", "installment", "interest charge"
    ],
    ("Shopping, Entertainment & Health", "Shopping"): [
        "tiffany", "loewe", "mytheresa", "polene", "strathberry",
        "altman luggage", "saks", "printemps", "patagonia", "cuyana",
        "sephora", "ulta", "muji", "uniqlo", "diptyque", "fueguia", "nicolai",
        "goods for the study", "amazon", "amzn", "apple store", "chillemi",
        "angelo's shoe", "new spring cleaners"
    ],
    ("Shopping, Entertainment & Health", "Entertainment"): [
        "telecharge", "carnegie hall", "lincoln center", "city center",
        "symphony space", "world music", "broadway", "amc ", "regal",
        "museum", "moma", "metropolitan museum", "marathon", "nyrr"
    ],
    ("Shopping, Entertainment & Health", "Health & Medical"): [
        "cvs", "walgreens", "duane reade", "pharmacy", "dental", "medical",
        "hospital", "clinic", "urgent care", "optometry"
    ],
    ("Fees & Misc", "Fees & Misc"): [
        "annual fee", "foreign transaction fee", "late fee", "fedex", "usps",
        "ups store", "dmv"
    ],
}

fixed_subcategories = {
    "housing",
    "utilities",
    "subscriptions & memberships",
    "installments & interest",
}

def _detect_recurring_merchants(df: pd.DataFrame) -> set:
    """Identifies merchants appearing across multiple months with consistent charges."""
    temp = df.copy()
    temp["Month"] = temp["Date"].dt.to_period("M")
    temp["CleanMerch"] = temp["Description"].str.lower().str.replace(r"\d+", "", regex=True).str.strip()
    counts = temp.groupby("CleanMerch")["Month"].nunique()
    return set(counts[counts >= 2].index)

def _match_category(desc_lower: str):
    for (cat, subcat), keywords in category_keywords.items():
        if any(kw in desc_lower for kw in keywords):
            return cat, subcat

    best_score = 0
    best_pair = ("Fees & Misc", "Fees & Misc")
    for (cat, subcat), keywords in category_keywords.items():
        for kw in keywords:
            score = fuzz.partial_ratio(kw, desc_lower)
            if score > best_score and score >= 88:
                best_score = score
                best_pair = (cat, subcat)
    return best_pair

def categorise_transactions(
    df: pd.DataFrame,
    home_city: str,
    home_state: str,
) -> pd.DataFrame:
    """Applies priority waterfall categorisation: Recurrence -> Trips/Travel -> Bank-Standard Categories."""
    result = df.copy()
    home_state_lower = home_state.strip().lower()
    home_transit_tokens = set(metro_transit_by_state.get(home_state_lower, []))
    recurring_merchants = _detect_recurring_merchants(result)

    categories = []
    subcategories = []
    is_fixed_flags = []

    for _, row in result.iterrows():
        desc_lower = row["Description"].lower()
        clean_merch = re.sub(r"\d+", "", desc_lower).strip()
        is_recurring = clean_merch in recurring_merchants

        is_travel_merchant = any(tm in desc_lower for tm in travel_merchants)

        # Only treat transit as out-of-town if it belongs exclusively to another state
        is_foreign_transit = False
        for state_code, tokens in metro_transit_by_state.items():
            if state_code == home_state_lower:
                continue
            for tok in tokens:
                if tok not in home_transit_tokens and tok in desc_lower:
                    is_foreign_transit = True
                    break
            if is_foreign_transit:
                break

        if (is_travel_merchant or is_foreign_transit) and not is_recurring:
            cat, subcat = "Travel & Trips", "Travel & Trips"
        else:
            cat, subcat = _match_category(desc_lower)

        fixed = (subcat.lower() in fixed_subcategories) or (is_recurring and cat != "Travel & Trips")
        categories.append(cat)
        subcategories.append(subcat)
        is_fixed_flags.append(fixed)

    result["Category"] = categories
    result["SubCategory"] = subcategories
    result["IsFixed"] = is_fixed_flags
    return result
