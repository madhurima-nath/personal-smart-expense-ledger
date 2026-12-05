import re
import pandas as pd
from rapidfuzz import fuzz

travel_merchants = [
    "delta air", "united air", "american air", "jetblue", "southwest",
    "alaska air", "spirit air", "frontier air", "british airways", "lufthansa",
    "air france", "emirates", "qatar air", "singapore air", "air canada",
    "chase travel", "amex travel", "capital one travel", "booking.com",
    "expedia", "hotels.com", "airbnb", "vrbo", "marriott", "hilton",
    "hyatt", "ihg", "westin", "sheraton", "four seasons", "ritz-carlton",
    "gateway arch", "lax flyaway", "amtrak", "enterprise rent", "hertz", "avis", "national car"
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

# Maps specific bank-supplied Category strings directly when available in the CSV
bank_category_map = {
    "travel": ("Travel & Trips", "Travel & Trips"),
    "airfare": ("Travel & Trips", "Travel & Trips"),
    "lodging": ("Travel & Trips", "Travel & Trips"),
    "hotel": ("Travel & Trips", "Travel & Trips"),
    "dining": ("Restaurants & Dining", "Restaurants & Dining"),
    "restaurant": ("Restaurants & Dining", "Restaurants & Dining"),
    "food & drink": ("Restaurants & Dining", "Restaurants & Dining"),
    "grocer": ("Groceries", "Groceries"),
    "supermarket": ("Groceries", "Groceries"),
    "subscription": ("Subscriptions & Installments", "Subscriptions & Memberships"),
    "membership": ("Subscriptions & Installments", "Subscriptions & Memberships"),
    "gas": ("Transportation", "Car, Gas & Insurance"),
    "automotive": ("Transportation", "Car, Gas & Insurance"),
    "entertainment": ("Shopping, Entertainment & Health", "Entertainment"),
    "health": ("Shopping, Entertainment & Health", "Health & Medical"),
    "medical": ("Shopping, Entertainment & Health", "Health & Medical"),
    "pharmacy": ("Shopping, Entertainment & Health", "Health & Medical"),
    "utilities": ("Housing & Utilities", "Utilities"),
    "phone": ("Housing & Utilities", "Utilities"),
    "internet": ("Housing & Utilities", "Utilities"),
    "fee": ("Fees & Misc", "Fees & Misc"),
}

# Broad bank labels checked after keyword & fuzzy rules so stores like Trader Joe's/Target aren't overridden
broad_bank_categories = {
    "merchandise": ("Shopping, Entertainment & Health", "Shopping"),
    "shopping": ("Shopping, Entertainment & Health", "Shopping"),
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
        "trader joe", "whole foods", "weee inc", "shoprite", "h mart", "h-mart", "hmart",
        "target", "katagiri", "ittadi", "harney & sons", "astor wines", "cho wine",
        "kroger", "wegmans", "aldi", "costco", "key food", "fairway", "gristedes"
    ],
    ("Restaurants & Dining", "Restaurants & Dining"): [
        "restaurant", "cafe", "coffee", "starbucks", "dunkin", "bakery",
        "uber eats", "doordash", "seamless", "grubhub", "chipotle",
        "sweetgreen", "bistro", "diner", "pizza", "sushi", "ramen", "thai",
        "kitchen", "grill", "tavern", "bar ", "pub ", "bagel", "deli", "tst*"
    ],
    ("Transportation", "Public Transit"): [
        "omny", "mta", "path", "metro-north", "lirr", "nj transit", "bart",
        "cta", "wmata", "mbta", "subway"
    ],
    ("Transportation", "Rideshare"): [
        "uber trip", "uber *trip", "lyft", "curb ", "yellow cab", "taxi"
    ],
    ("Transportation", "Car, Gas & Insurance"): [
        "shell", "exxon", "chevron", "bp ", "sunoco", "mobil", "geico",
        "progressive", "state farm", "parking", "ezpass", "e-zpass"
    ],
    ("Subscriptions & Installments", "Subscriptions & Memberships"): [
        "netflix", "spotify", "hulu", "disney+", "hbo", "max.com",
        "https://apple.com", "apple services", "viki", "bite toothpaste",
        "dollar shave", "naked nutrition", "dropps", "equinox",
        "planet fitness", "crunch", "gym", "martial arts", "uber one",
        "dashpass", "nytimes", "new york times", "wsj", "substack", "patreon"
    ],
    ("Subscriptions & Installments", "Installments & Interest"): [
        "affirm", "klarna", "afterpay", "installment", "interest charge"
    ],
    ("Shopping, Entertainment & Health", "Shopping"): [
        "tiffany", "loewe", "mytheresa", "polene", "strathberry",
        "altman luggage", "saks", "printemps", "patagonia", "cuyana",
        "sephora", "ulta", "muji", "uniqlo", "diptyque", "fueguia", "nicolai",
        "goods for the study", "amazon", "amzn", "apple store", "chillemi",
        "angelo's shoe", "new spring cleaners", "zara", "h&m", "nordstrom",
        "bloomingdale", "macy's", "nike", "lululemon", "ikea", "home depot"
    ],
    ("Shopping, Entertainment & Health", "Entertainment"): [
        "telecharge", "carnegie hall", "lincoln center", "city center",
        "symphony space", "world music", "broadway", "amc ", "regal",
        "angelika", "ifc center", "film forum", "museum", "moma",
        "metropolitan museum", "guggenheim", "whitney", "marathon", "nyrr",
        "ticketmaster", "stubhub", "eventbrite"
    ],
    ("Shopping, Entertainment & Health", "Health & Medical"): [
        "cvs", "walgreens", "duane reade", "pharmacy", "dental", "dentist",
        "medical", "hospital", "clinic", "urgent care", "citymd", "optometry",
        "vision", "doctor", "dermatology", "one medical", "quest diag"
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


def _match_category(desc_lower: str, bank_cat_lower: str):
    # 1. Check specific overrides first (e.g., Rideshare vs. Public Transit vs. Subscriptions)
    specific_overrides = [
        ("Transportation", "Public Transit"),
        ("Transportation", "Rideshare"),
        ("Subscriptions & Installments", "Subscriptions & Memberships"),
        ("Subscriptions & Installments", "Installments & Interest"),
        ("Housing & Utilities", "Housing"),
        ("Housing & Utilities", "Utilities"),
    ]
    for pair in specific_overrides:
        if any(kw in desc_lower for kw in category_keywords[pair]):
            return pair

    # 2. Use specific bank-supplied Category column directly when present and meaningful
    if bank_cat_lower and bank_cat_lower not in {"other", "miscellaneous", "misc", "other services"}:
        for bank_kw, mapped_pair in bank_category_map.items():
            if bank_kw in bank_cat_lower:
                return mapped_pair

    # 3. Direct keyword match on description
    for (cat, subcat), keywords in category_keywords.items():
        if any(kw in desc_lower for kw in keywords):
            return cat, subcat

    # 4. Fuzzy fallback on description
    best_score = 0
    best_pair = None
    for (cat, subcat), keywords in category_keywords.items():
        for kw in keywords:
            score = fuzz.partial_ratio(kw, desc_lower)
            if score > best_score and score >= 88:
                best_score = score
                best_pair = (cat, subcat)
    if best_pair:
        return best_pair

    # 5. Broad bank category fallback ("Merchandise" / "Shopping") if no merchant matched
    if bank_cat_lower:
        for bank_kw, mapped_pair in broad_bank_categories.items():
            if bank_kw in bank_cat_lower:
                return mapped_pair

    return "Fees & Misc", "Fees & Misc"

def categorise_transactions(
    df: pd.DataFrame,
    home_city: str,
    home_state: str,
) -> pd.DataFrame:
    """Applies priority waterfall categorisation: Recurrence -> Trips/Travel -> Bank Category -> Keywords."""
    result = df.copy()
    home_state_lower = home_state.strip().lower()
    home_transit_tokens = set(metro_transit_by_state.get(home_state_lower, []))
    recurring_merchants = _detect_recurring_merchants(result)

    categories = []
    subcategories = []
    is_fixed_flags = []

    for _, row in result.iterrows():
        desc_lower = str(row["Description"]).lower()
        bank_cat_lower = str(row.get("BankCategory", "")).strip().lower()
        clean_merch = re.sub(r"\d+", "", desc_lower).strip()
        is_recurring = clean_merch in recurring_merchants

        is_travel_merchant = any(tm in desc_lower for tm in travel_merchants)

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

        # Distinguish local transit/rideshare from genuine out-of-town travel
        is_local_transit = any(
            tok in desc_lower
            for tok in category_keywords[("Transportation", "Public Transit")]
            + category_keywords[("Transportation", "Rideshare")]
        )
        is_bank_travel = (bank_cat_lower in {"travel", "airfare", "lodging", "hotel"}) and not is_local_transit

        if (is_travel_merchant or is_bank_travel or is_foreign_transit) and not is_recurring:
            cat, subcat = "Travel & Trips", "Travel & Trips"
        else:
            cat, subcat = _match_category(desc_lower, bank_cat_lower)

        fixed = (subcat.lower() in fixed_subcategories) or (is_recurring and cat != "Travel & Trips")
        categories.append(cat)
        subcategories.append(subcat)
        is_fixed_flags.append(fixed)

    result["Category"] = categories
    result["SubCategory"] = subcategories
    result["IsFixed"] = is_fixed_flags
    return result
