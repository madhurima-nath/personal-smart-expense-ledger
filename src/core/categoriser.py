import json
import math
from pathlib import Path
import re
import pandas as pd

try:
    from rapidfuzz import fuzz
except ImportError:
    from difflib import SequenceMatcher

    class _FallbackFuzz:
        @staticmethod
        def partial_ratio(a: str, b: str) -> float:
            if not a or not b:
                return 0.0
            short, long_s = (a, b) if len(a) <= len(b) else (b, a)
            m = len(short)
            best = 0.0
            for i in range(len(long_s) - m + 1):
                score = SequenceMatcher(None, short, long_s[i : i + m]).ratio() * 100
                if score > best:
                    best = score
            return best

        @staticmethod
        def token_set_ratio(a: str, b: str) -> float:
            t1 = " ".join(sorted(set(a.split())))
            t2 = " ".join(sorted(set(b.split())))
            return SequenceMatcher(None, t1, t2).ratio() * 100

    fuzz = _FallbackFuzz()

def _load_geo_data():
    data_dir = Path(__file__).resolve().parent.parent / "data"
    cities_file = data_dir / "cities5000.json"
    states_file = data_dir / "us_states.json"
    countries_file = data_dir / "countries.json"
    if cities_file.exists() and states_file.exists():
        cities = json.loads(cities_file.read_text(encoding="utf-8"))
        states = json.loads(states_file.read_text(encoding="utf-8"))
        countries = json.loads(countries_file.read_text(encoding="utf-8")) if countries_file.exists() else {}
        return cities, states, countries
    import geonamescache
    gc = geonamescache.GeonamesCache(min_city_population=5000)
    return gc.get_cities(), gc.get_us_states(), gc.get_countries()

_all_cities, _raw_us_states, _raw_countries = _load_geo_data()
_us_states_by_name = {v["name"].lower(): k for k, v in _raw_us_states.items()}
_us_state_codes = set(_raw_us_states.keys())
_countries_by_name = {v["name"].lower(): k for k, v in _raw_countries.items()}

_country_terms = (
    set(_countries_by_name.keys())
    | {code.lower() for code in _raw_countries.keys() if len(code) >= 2}
    | {info.get("iso3", "").lower() for info in _raw_countries.values() if info.get("iso3")}
    | {"usa", "uk", "uae"}
)
_country_tokens_re = re.compile(
    r"\b(?:" + "|".join(re.escape(t) for t in sorted(_country_terms, key=len, reverse=True) if len(t) >= 2) + r")\s*$"
)

_city_aliases = {
    "nyc": "new york city",
    "new york": "new york city",
    "manhattan": "new york city",
    "brooklyn": "new york city",
    "queens": "new york city",
    "bronx": "new york city",
    "staten island": "new york city",
    "la": "los angeles",
    "sf": "san francisco",
    "dc": "washington",
}

def _haversine_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r_miles = 3958.8
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * r_miles * math.atan2(math.sqrt(a), math.sqrt(1 - a))

def _lookup_city_coords(city_name: str, state_code: str, country_code: str):
    city_l = _city_aliases.get(city_name.strip().lower(), city_name.strip().lower())
    candidates = [
        c for c in _all_cities.values()
        if c["countrycode"] == country_code
        and (not state_code or c["admin1code"] == state_code)
        and c["name"].strip().lower() == city_l
    ]
    if candidates:
        best = max(candidates, key=lambda c: c.get("population", 0))
        return best["latitude"], best["longitude"]
    return None

def _find_home_coords(home_city: str, home_state: str, home_country: str = "United States"):
    country_input = home_country.strip().lower()
    if len(country_input) == 2 and country_input.upper() in _raw_countries:
        country_code = country_input.upper()
    else:
        country_code = _countries_by_name.get(country_input, "US")

    state_code = ""
    if country_code == "US" and home_state:
        state_input = home_state.strip().lower()
        if len(state_input) == 2 and state_input.upper() in _us_state_codes:
            state_code = state_input.upper()
        else:
            state_code = _us_states_by_name.get(state_input, "")

    coords = _lookup_city_coords(home_city, state_code, country_code)
    if coords:
        return coords[0], coords[1], country_code, state_code

    country_cities = [c for c in _all_cities.values() if c["countrycode"] == country_code]
    if country_cities:
        best = max(country_cities, key=lambda c: c.get("population", 0))
        return best["latitude"], best["longitude"], country_code, state_code
    return None

def _build_city_index(country_code: str):
    """Indexes cities (pop >= 15k) by lowercase name -> list of (state_code, lat, lon) for structured address lookup."""
    index = {}
    for c in _all_cities.values():
        if c["countrycode"] != country_code or c.get("population", 0) < 15000:
            continue
        name_l = c["name"].strip().lower()
        index.setdefault(name_l, []).append((c["admin1code"], c["latitude"], c["longitude"]))
    return index

def _extract_distance_miles(desc_lower: str, home_info, city_index: dict):
    """Parses trailing structured City/State/ZIP block (never street names) and returns distance in miles from home."""
    if not home_info:
        return None
    home_lat, home_lon, country_code, _ = home_info

    cleaned = re.sub(
        r"\b\d+\s+(?:[nsew]\s+)?[a-z0-9\s]+?\b(?:st|street|ave|avenue|rd|road|blvd|boulevard|dr|drive|ln|lane|way|pkwy|parkway|pl|place|ct|court)\b",
        " ",
        desc_lower,
    )
    cleaned = re.sub(r"\(\s*(?:return|refund|credit|reversal)\s*\)", " ", cleaned)
    cleaned = _country_tokens_re.sub(" ", cleaned)

    if country_code == "US":
        m = re.search(r"\b([a-z][a-z\s]{2,25}?)\s+(?:\d{5}(?:-\d{4})?\s+)?([a-z]{2})\s*$", cleaned.strip())
        if m:
            city_tok = _city_aliases.get(m.group(1).strip(), m.group(1).strip())
            state_tok = m.group(2).upper()
            if state_tok in _us_state_codes:
                for st_code, lat, lon in city_index.get(city_tok, []):
                    if st_code == state_tok:
                        return _haversine_miles(home_lat, home_lon, lat, lon)
                state_cities = [c for c in _all_cities.values() if c["countrycode"] == "US" and c["admin1code"] == state_tok]
                if state_cities:
                    rep = max(state_cities, key=lambda c: c.get("population", 0))
                    return _haversine_miles(home_lat, home_lon, rep["latitude"], rep["longitude"])

    for city_name, entries in city_index.items():
        if len(city_name) < 6:
            continue
        if re.search(r"\b" + re.escape(city_name) + r"(?=\b|\d)", cleaned):
            _, lat, lon = entries[0]
            return _haversine_miles(home_lat, home_lon, lat, lon)

    return None

bank_category_map = {
    "travel": ("Travel & Vacation", "Travel & Vacation"),
    "airfare": ("Travel & Vacation", "Travel & Vacation"),
    "airline": ("Travel & Vacation", "Travel & Vacation"),
    "lodging": ("Travel & Vacation", "Travel & Vacation"),
    "hotel": ("Travel & Vacation", "Travel & Vacation"),
    "dining": ("Restaurants & Dining", "Restaurants & Dining"),
    "restaurant": ("Restaurants & Dining", "Restaurants & Dining"),
    "food & drink": ("Restaurants & Dining", "Restaurants & Dining"),
    "food and drink": ("Restaurants & Dining", "Restaurants & Dining"),
    "grocer": ("Groceries", "Groceries"),
    "supermarket": ("Groceries", "Groceries"),
    "subscription": ("Subscriptions & Installments", "Subscriptions & Memberships"),
    "membership": ("Subscriptions & Installments", "Subscriptions & Memberships"),
    "gas": ("Transportation", "Car, Gas & Insurance"),
    "fuel": ("Transportation", "Car, Gas & Insurance"),
    "automotive": ("Transportation", "Car, Gas & Insurance"),
    "entertainment": ("Shopping", "Entertainment"),
    "arts": ("Shopping", "Entertainment"),
    "recreation": ("Shopping", "Entertainment"),
    "health": ("Shopping", "Health & Medical"),
    "medical": ("Shopping", "Health & Medical"),
    "pharmacy": ("Shopping", "Health & Medical"),
    "utilities": ("Housing & Utilities", "Utilities"),
    "telecom": ("Housing & Utilities", "Utilities"),
    "phone": ("Housing & Utilities", "Utilities"),
    "internet": ("Housing & Utilities", "Utilities"),
    "merchandise": ("Shopping", "Shopping"),
    "shopping": ("Shopping", "Shopping"),
    "retail": ("Shopping", "Shopping"),
    "department store": ("Shopping", "Shopping"),
    "apparel": ("Shopping", "Shopping"),
    "clothing": ("Shopping", "Shopping"),
    "electronics": ("Shopping", "Shopping"),
    "home improvement": ("Shopping", "Shopping"),
    "personal care": ("Shopping", "Shopping"),
    "services": ("Shopping", "Shopping"),
    "fee": ("Fees & Misc", "Fees & Misc"),
}

vague_bank_categories = {
    "other",
    "others",
    "general",
    "miscellaneous",
    "misc",
    "adjustment",
    "adjustments",
    "credit",
    "credits",
    "return",
    "returns",
}

concept_keywords = {
    ("Travel & Vacation", "Travel & Vacation"): [
        "airline", "airlines", "airways", "airport", "hotel", "lodging", "resort", "car rental", "amtrak", "cruise"
    ],
    ("Housing & Utilities", "Housing"): [
        "rent", "apartment", "mortgage", "renters ins"
    ],
    ("Housing & Utilities", "Utilities"): [
        "electric bill", "electricity", "water bill", "gas utility", "internet", "wireless", "telecom"
    ],
    ("Groceries", "Groceries"): [
        "grocery", "groceries", "supermarket", "supermkt", "produce", "butcher"
    ],
    ("Restaurants & Dining", "Restaurants & Dining"): [
        "restaurant", "cafe", "coffee", "bakery", "bistro", "diner", "pizza",
        "sushi", "ramen", "kitchen", "grill", "tavern", "bagel", "deli", "eatery", "tst*"
    ],
    ("Transportation", "Public Transit"): [
        "metro", "subway", "transit", "rail", "commuter", "bus", "ferry"
    ],
    ("Transportation", "Rideshare"): [
        "rideshare", "taxi", "cab ", "lyft", "uber trip", "uber *trip"
    ],
    ("Transportation", "Car, Gas & Insurance"): [
        "gas station", "fuel", "parking", "garage", "toll", "ezpass", "e-zpass", "auto ins"
    ],
    ("Subscriptions & Installments", "Subscriptions & Memberships"): [
        "subscription", "membership", "recurring", "https://apple.com", "itunes", "patreon", "substack"
    ],
    ("Subscriptions & Installments", "Installments & Interest"): [
        "installment", "affirm", "klarna", "afterpay", "interest charge"
    ],
    ("Shopping", "Entertainment"): [
        "concert", "opera", "symphony", "philharmonic", "ballet", "theatre",
        "theater", "cinema", "museum", "gallery", "festival", "tickets", "box office"
    ],
    ("Shopping", "Health & Medical"): [
        "pharmacy", "drugstore", "dental", "dentist", "medical", "hospital",
        "clinic", "urgent care", "optometry", "vision", "doctor"
    ],
    ("Fees & Misc", "Fees & Misc"): [
        "annual fee", "foreign transaction fee", "late fee", "postage", "shipping", "dmv"
    ],
}

fixed_subcategories = {
    "housing",
    "utilities",
    "subscriptions & memberships",
    "installments & interest",
}

def _clean_merchant_core(desc: str) -> str:
    """Extracts the core merchant identity by stripping return tags, street addresses, country/zip, and digits."""
    s = str(desc).lower()
    s = re.sub(r"\(\s*(?:return|refund|credit|reversal)\s*\)", " ", s)
    s = re.sub(r"\b(?:return|refund|reversal)\b", " ", s)
    s = re.sub(
        r"\b\d+\s+(?:[nsew]\s+)?[a-z0-9\s]+?\b(?:st|street|ave|avenue|rd|road|blvd|boulevard|dr|drive|ln|lane|way|pkwy|parkway|pl|place|ct|court)\b.*",
        " ",
        s,
    )
    s = _country_tokens_re.sub(" ", s)
    s = re.sub(r"\d+", " ", s)
    return re.sub(r"\s+", " ", s).strip()

def _detect_recurring_merchants(df: pd.DataFrame) -> set:
    """Identifies merchants billing the exact same dollar amount across 2+ different months (any interval)."""
    temp = df[df["Amount"] > 0].copy()
    temp["Month"] = temp["Date"].dt.to_period("M")
    temp["CleanMerch"] = temp["Description"].map(_clean_merchant_core)
    temp["ExactAmt"] = temp["Amount"].astype(float).round(2)

    recurring = set()
    for (merch, amt), grp in temp.groupby(["CleanMerch", "ExactAmt"]):
        if not merch or amt <= 0:
            continue
        if grp["Month"].nunique() >= 2:
            recurring.add(merch)

    return recurring

def _match_bank_category(bank_cat_lower: str):
    """Fuzzy-matches bank-supplied category against bank_category_map (ignoring vague/accounting labels)."""
    if not bank_cat_lower:
        return None
    if any(bank_cat_lower == v or v in bank_cat_lower.split() for v in vague_bank_categories):
        return None

    for bank_kw, mapped_pair in bank_category_map.items():
        if bank_kw in bank_cat_lower:
            return mapped_pair

    best_score = 0
    best_pair = None
    for bank_kw, mapped_pair in bank_category_map.items():
        score = fuzz.token_set_ratio(bank_kw, bank_cat_lower)
        if score > best_score and score >= 82:
            best_score = score
            best_pair = mapped_pair
    return best_pair

def _match_concept_keywords(desc_lower: str):
    """Fuzzy-matches description against universal category nouns (no brand lists)."""
    for (cat, subcat), keywords in concept_keywords.items():
        for kw in keywords:
            if re.search(r"\b" + re.escape(kw) + r"\b", desc_lower):
                return cat, subcat

    best_score = 0
    best_pair = None
    for (cat, subcat), keywords in concept_keywords.items():
        for kw in keywords:
            if len(kw) < 5:
                continue
            score = fuzz.partial_ratio(kw, desc_lower)
            if score > best_score and score >= 90:
                best_score = score
                best_pair = (cat, subcat)
    return best_pair

def categorise_transactions(
    df: pd.DataFrame,
    home_city: str,
    home_state: str,
    home_country: str = "United States",
) -> pd.DataFrame:
    """Applies priority waterfall: Bank Category -> Universal Concepts -> Exact-Amount Subscriptions -> Distance Travel -> Refund Sync."""
    result = df.copy()
    result["Date"] = pd.to_datetime(result["Date"], format="mixed")
    recurring_merchants = _detect_recurring_merchants(result)
    home_info = _find_home_coords(home_city, home_state, home_country)
    city_index = _build_city_index(home_info[2]) if home_info else {}

    categories = []
    subcategories = []
    is_fixed_flags = []
    refund_flags = []

    for _, row in result.iterrows():
        desc_lower = str(row["Description"]).lower()
        raw_bank_cat = row.get("BankCategory")
        bank_cat_lower = str(raw_bank_cat).strip().lower() if pd.notna(raw_bank_cat) else ""
        core_merch = _clean_merchant_core(desc_lower)
        is_recurring = core_merch in recurring_merchants
        is_refund = (float(row.get("Amount", 0)) < 0) or bool(re.search(r"\b(?:return|refund|reversal)\b", desc_lower))

        dist_miles = _extract_distance_miles(desc_lower, home_info, city_index)
        is_distant = (dist_miles is not None) and (dist_miles >= 100.0)

        # 1. Bank Category runs FIRST (unless vague/accounting)
        bank_match = _match_bank_category(bank_cat_lower)
        concept_match = _match_concept_keywords(desc_lower)

        if bank_match:
            cat, subcat = bank_match
            # Refine broad bank labels ("Merchandise"/"Services") if description has clear concept nouns
            if (cat, subcat) == ("Shopping", "Shopping") and concept_match:
                cat, subcat = concept_match
        elif concept_match:
            # 2. Secondary signal: universal concept nouns when bank category is vague or unmapped
            cat, subcat = concept_match
        else:
            cat, subcat = "Fees & Misc", "Fees & Misc"

        # 3. True Subscriptions: exact same dollar amount repeated across 2+ months
        if is_recurring and not is_refund and cat in {"Shopping", "Fees & Misc"}:
            cat, subcat = "Subscriptions & Installments", "Subscriptions & Memberships"

        # 4. Out-of-town travel (>= 100 miles from home) for non-subscription, non-refund, non-grocery/utility items
        if is_distant and not is_refund and not is_recurring and cat not in {"Groceries", "Housing & Utilities", "Subscriptions & Installments"}:
            cat, subcat = "Travel & Vacation", "Travel & Vacation"

        fixed = (subcat.lower() in fixed_subcategories) or (is_recurring and cat != "Travel & Vacation")
        categories.append(cat)
        subcategories.append(subcat)
        is_fixed_flags.append(fixed)
        refund_flags.append(is_refund)

    result["Category"] = categories
    result["SubCategory"] = subcategories
    result["IsFixed"] = is_fixed_flags

    # 5. Post-pass: sync every refund/return row to its matching positive purchase
    core_keys = result["Description"].map(_clean_merchant_core)
    positive_merchants = [
        (core_keys.loc[idx], row["Category"], row["SubCategory"], row["IsFixed"])
        for idx, row in result.iterrows()
        if not refund_flags[idx] and core_keys.loc[idx]
    ]

    for idx, is_ref in enumerate(refund_flags):
        if not is_ref:
            continue
        r_key = core_keys.iloc[idx]
        if not r_key:
            continue
        best_score = 0
        best_match = None
        for p_key, p_cat, p_subcat, p_fixed in positive_merchants:
            if r_key == p_key:
                best_match = (p_cat, p_subcat, p_fixed)
                break
            score = fuzz.token_set_ratio(r_key, p_key)
            if score > best_score and score >= 75:
                best_score = score
                best_match = (p_cat, p_subcat, p_fixed)
        if best_match:
            result.iloc[idx, result.columns.get_loc("Category")] = best_match[0]
            result.iloc[idx, result.columns.get_loc("SubCategory")] = best_match[1]
            result.iloc[idx, result.columns.get_loc("IsFixed")] = best_match[2]

    return result
