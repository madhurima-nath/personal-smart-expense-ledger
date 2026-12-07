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

travel_merchants = [
    "delta air", "united air", "american air", "jetblue", "southwest",
    "alaska air", "spirit air", "frontier air", "british airways", "lufthansa",
    "air france", "emirates", "qatar air", "singapore air", "air canada",
    "chase travel", "amex travel", "capital one travel", "booking.com",
    "expedia", "hotels.com", "airbnb", "vrbo", "marriott", "hilton",
    "hyatt", "ihg", "westin", "sheraton", "four seasons", "ritz-carlton",
    "gateway arch", "lax flyaway", "amtrak", "enterprise rent", "hertz", "avis", "national car",
    "airport"
]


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
_countries_by_name = {v["name"].lower(): k for k, v in _raw_countries.items()}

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

_nyc_metro_exclusions = {
    "new york", "new york city", "nyc", "manhattan", "brooklyn",
    "queens", "bronx", "staten island", "lafayette", "broadway",
    "jersey city", "hoboken", "newark", "weehawken", "fort lee",
    "hartsdale", "white plains", "yonkers", "scarsdale", "new rochelle",
}

_street_word_exclusions = {
    "spring", "central", "union", "orange", "garden", "forest", "lake",
    "river", "valley", "summit", "madison", "jackson", "franklin", "clinton",
    "washington", "lincoln", "jefferson", "monroe", "warren", "wayne", "kent",
    "aurora", "canton", "salem", "clifton", "plainfield", "westfield",
}


def _haversine_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calculates great-circle distance in miles between two (lat, lon) points."""
    r_miles = 3958.8
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * r_miles * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _find_home_coords(home_city: str, home_state: str, home_country: str = "United States"):
    """Finds (latitude, longitude, country_code, state_code) for any global city."""
    raw_city = home_city.strip().lower()
    city_l = _city_aliases.get(raw_city, raw_city)

    country_input = home_country.strip().lower()
    if len(country_input) == 2 and country_input.upper() in _raw_countries:
        country_code = country_input.upper()
    else:
        country_code = _countries_by_name.get(country_input, "US")

    state_code = ""
    if country_code == "US" and home_state:
        state_input = home_state.strip().lower()
        if len(state_input) == 2 and state_input.upper() in _us_states_by_name.values():
            state_code = state_input.upper()
        else:
            state_code = _us_states_by_name.get(state_input, "")

    candidates = [
        c for c in _all_cities.values()
        if c["countrycode"] == country_code
        and (not state_code or c["admin1code"] == state_code)
        and c["name"].strip().lower() == city_l
    ]
    if candidates:
        best = max(candidates, key=lambda c: c.get("population", 0))
        return best["latitude"], best["longitude"], country_code, state_code

    country_cities = [c for c in _all_cities.values() if c["countrycode"] == country_code]
    if country_cities:
        best = max(country_cities, key=lambda c: c.get("population", 0))
        return best["latitude"], best["longitude"], country_code, state_code

    return None


def _build_distant_city_pattern(home_city: str, home_state: str, home_country: str = "United States", min_miles: float = 100.0):
    """Matches major cities (pop >= 25k) in the user's country at least `min_miles` from home."""
    coords = _find_home_coords(home_city, home_state, home_country)
    if not coords:
        return None

    home_lat, home_lon, country_code, home_state_code = coords
    raw_city = home_city.strip().lower()
    home_city_l = _city_aliases.get(raw_city, raw_city)
    distant_names = set()

    excluded_states = {home_state_code} if home_state_code else set()
    if country_code == "US" and home_state_code in {"NY", "NJ", "CT"}:
        excluded_states.update({"NY", "NJ", "CT"})

    for c in _all_cities.values():
        if c["countrycode"] != country_code:
            continue
        if c.get("population", 0) < 25000:
            continue
        if country_code == "US" and c["admin1code"] in excluded_states:
            continue

        name_l = c["name"].strip().lower()
        if (
            len(name_l) < 6
            or name_l == home_city_l
            or name_l in _street_word_exclusions
            or (country_code == "US" and name_l in _nyc_metro_exclusions)
        ):
            continue

        dist = _haversine_miles(home_lat, home_lon, c["latitude"], c["longitude"])
        if dist >= min_miles:
            distant_names.add(name_l)

    if not distant_names:
        return None

    escaped = [re.escape(name) for name in sorted(distant_names, key=len, reverse=True)]
    return re.compile(r"\b(?:" + "|".join(escaped) + r")(?=\b|\d)")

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
    "transportation": ("Transportation", "Public Transit"),
    "transit": ("Transportation", "Public Transit"),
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
    "other": ("Shopping", "Shopping"),
    "other services": ("Shopping", "Shopping"),
    "general": ("Shopping", "Shopping"),
    "miscellaneous": ("Fees & Misc", "Fees & Misc"),
    "misc": ("Fees & Misc", "Fees & Misc"),
}

category_keywords = {
    ("Housing & Utilities", "Housing"): [
        "rent", "apartment", "mortgage", "renters ins"
    ],
    ("Housing & Utilities", "Utilities"): [
        "verizon", "at&t", "t-mobile", "comcast", "xfinity", "con edison",
        "electric", "water bill", "gas utility", "spectrum"
    ],
    ("Groceries", "Groceries"): [
        "trader joe", "whole foods", "h mart", "h-mart", "hmart",
        "supermarket", "grocery", "groceries"
    ],
    ("Restaurants & Dining", "Restaurants & Dining"): [
        "restaurant", "cafe", "coffee", "bakery", "uber eats", "doordash",
        "seamless", "grubhub", "bistro", "diner", "pizza", "sushi", "ramen",
        "kitchen", "grill", "tavern", "bagel", "deli", "tst*"
    ],
    ("Transportation", "Public Transit"): [
        "omny", "mta", "path", "metro-north", "lirr", "nj transit", "bart",
        "cta", "wmata", "mbta", "clipper", "subway", "transit", "rail", "commuter"
    ],
    ("Transportation", "Rideshare"): [
        "uber trip", "uber *trip", "lyft", "curb ", "yellow cab", "taxi"
    ],
    ("Transportation", "Car, Gas & Insurance"): [
        "shell", "exxon", "chevron", "sunoco", "mobil", "geico",
        "progressive", "state farm", "parking", "ezpass", "e-zpass"
    ],
    ("Subscriptions & Installments", "Subscriptions & Memberships"): [
        "netflix", "spotify", "hulu", "disney+", "hbo", "max.com",
        "apple services", "gym", "uber one", "dashpass", "substack", "patreon"
    ],
    ("Subscriptions & Installments", "Installments & Interest"): [
        "affirm", "klarna", "afterpay", "installment", "interest charge"
    ],
    ("Shopping", "Entertainment"): [
        "ticketmaster", "stubhub", "eventbrite", "broadway", "museum", "cinema", "theater"
    ],
    ("Shopping", "Health & Medical"): [
        "cvs", "walgreens", "duane reade", "pharmacy", "dental", "dentist",
        "medical", "hospital", "clinic", "urgent care", "optometry", "vision"
    ],
    ("Fees & Misc", "Fees & Misc"): [
        "annual fee", "foreign transaction fee", "late fee", "fedex", "usps", "ups store", "dmv"
    ],
}

fixed_subcategories = {
    "housing",
    "utilities",
    "subscriptions & memberships",
    "installments & interest",
}
def _clean_merchant_core(desc: str) -> str:
    """Strips numbers, return tags, and trailing street/city/state/zip noise to get the core merchant name."""
    s = str(desc).lower()
    s = re.sub(r"\(\s*(?:return|refund|credit|reversal)\s*\)", " ", s)
    s = re.sub(r"\b(?:return|refund|reversal)\b", " ", s)
    s = re.sub(r"\b\d+\s+(?:[nsew]\s+)?[a-z]+\s+(?:st|street|ave|avenue|rd|road|blvd|dr|drive|ln|lane|way|pkwy|pl|ct)\b.*", " ", s)
    s = re.sub(r"\b(?:usa|united states)\b", " ", s)
    s = re.sub(r"\d+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _detect_recurring_merchants(df: pd.DataFrame) -> set:
    """Identifies (merchant, price-tier) pairs billed monthly (~18-45d) or yearly (~330-400d)."""
    temp = df[df["Amount"] > 0].copy()
    temp["Month"] = temp["Date"].dt.to_period("M")
    temp["CleanMerch"] = temp["Description"].str.lower().str.replace(r"\d+", "", regex=True).str.strip()
    temp["PriceBucket"] = temp["Amount"].astype(float).round(0)

    street_re = re.compile(
        r"\b\d+\s+(?:[nsew]\s+)?[a-z]+\s+(?:st|street|ave|avenue|rd|road|blvd|dr|drive|ln|lane|way|pkwy|pl|ct)\b"
    )

    recurring = set()
    for (merch, _bucket), grp in temp.groupby(["CleanMerch", "PriceBucket"]):
        if len(grp) < 2:
            continue
        if grp["Description"].str.lower().str.contains(street_re, regex=True).any():
            continue

        dates = grp["Date"].sort_values()
        gaps = dates.diff().dt.days.dropna()
        med_gap = gaps.median()

        is_monthly = (grp["Month"].nunique() >= 2) and (18 <= med_gap <= 45)
        is_yearly = (330 <= med_gap <= 400)

        if is_monthly or is_yearly:
            recurring.add(merch)

    return recurring


def _match_bank_category(bank_cat_lower: str):
    """Matches bank-supplied category using exact substring first, then fuzzy token-set ratio."""
    if not bank_cat_lower:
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


def _match_category(desc_lower: str, bank_cat_lower: str):
    structural_overrides = [
        ("Transportation", "Public Transit"),
        ("Transportation", "Rideshare"),
        ("Subscriptions & Installments", "Subscriptions & Memberships"),
        ("Subscriptions & Installments", "Installments & Interest"),
        ("Housing & Utilities", "Housing"),
        ("Housing & Utilities", "Utilities"),
    ]
    for pair in structural_overrides:
        if any(kw in desc_lower for kw in category_keywords[pair]):
            return pair, False

    bank_match = _match_bank_category(bank_cat_lower)
    if bank_match:
        return bank_match, True

    for (cat, subcat), keywords in category_keywords.items():
        if any(kw in desc_lower for kw in keywords):
            return (cat, subcat), False

    best_score = 0
    best_pair = None
    for (cat, subcat), keywords in category_keywords.items():
        for kw in keywords:
            if len(kw) < 5:
                continue
            score = fuzz.partial_ratio(kw, desc_lower)
            if score > best_score and score >= 90:
                best_score = score
                best_pair = (cat, subcat)
    if best_pair:
        return best_pair, False

    if bank_cat_lower:
        for bank_kw, mapped_pair in vague_bank_categories.items():
            if bank_kw in bank_cat_lower or fuzz.token_set_ratio(bank_kw, bank_cat_lower) >= 85:
                return mapped_pair, True

    return ("Fees & Misc", "Fees & Misc"), False


def categorise_transactions(
    df: pd.DataFrame,
    home_city: str,
    home_state: str,
    home_country: str = "United States",
) -> pd.DataFrame:
    """Applies priority waterfall: Bank Category -> Structural/Fuzzy Keywords -> Recurring Promotion -> Refund Sync."""
    result = df.copy()
    result["Date"] = pd.to_datetime(result["Date"], format="mixed")
    recurring_merchants = _detect_recurring_merchants(result)
    distant_city_regex = _build_distant_city_pattern(home_city, home_state, home_country=home_country, min_miles=100.0)

    categories = []
    subcategories = []
    is_fixed_flags = []
    refund_flags = []

    for _, row in result.iterrows():
        desc_lower = str(row["Description"]).lower()
        raw_bank_cat = row.get("BankCategory")
        bank_cat_lower = str(raw_bank_cat).strip().lower() if pd.notna(raw_bank_cat) else ""
        clean_merch = re.sub(r"\d+", "", desc_lower).strip()
        is_recurring = clean_merch in recurring_merchants
        is_refund = (float(row.get("Amount", 0)) < 0) or bool(re.search(r"\b(?:return|refund|reversal)\b", desc_lower))

        is_travel_merchant = any(tm in desc_lower for tm in travel_merchants)
        is_local_transit = any(
            tok in desc_lower
            for tok in category_keywords[("Transportation", "Public Transit")]
            + category_keywords[("Transportation", "Rideshare")]
        )

        if is_travel_merchant and not is_local_transit and not is_recurring:
            cat, subcat = "Travel & Vacation", "Travel & Vacation"
            matched_from_bank = False
        else:
            (cat, subcat), matched_from_bank = _match_category(desc_lower, bank_cat_lower)

            is_vague_bank = (not bank_cat_lower) or any(v in bank_cat_lower for v in vague_bank_categories)
            is_digital_bill = bool(re.search(r"\b(?:apple\.com/bill|itunes|google \*|patreon|substack)\b", desc_lower))
            if (is_recurring or is_digital_bill) and not is_refund and is_vague_bank and cat in {"Shopping", "Fees & Misc"}:
                cat, subcat = "Subscriptions & Installments", "Subscriptions & Memberships"

            if not is_refund and not matched_from_bank and cat == "Fees & Misc" and not is_recurring and distant_city_regex:
                desc_no_streets = re.sub(
                    r"\b\d+\s+(?:[nsew]\s+)?[a-z]+\s+(?:st|street|ave|avenue|rd|road|blvd|dr|drive|ln|lane|way|pkwy|pl|ct)\b",
                    "",
                    desc_lower,
                )
                if distant_city_regex.search(desc_no_streets):
                    cat, subcat = "Travel & Vacation", "Travel & Vacation"

        fixed = (subcat.lower() in fixed_subcategories) or (is_recurring and cat != "Travel & Vacation")
        categories.append(cat)
        subcategories.append(subcat)
        is_fixed_flags.append(fixed)
        refund_flags.append(is_refund)

    result["Category"] = categories
    result["SubCategory"] = subcategories
    result["IsFixed"] = is_fixed_flags

    # Second pass: sync EVERY return/refund row to the matching positive purchase's category (exact or fuzzy merchant)
    core_keys = result["Description"].map(_clean_merchant_core)
    positive_merchants = []
    for idx, row in result.iterrows():
        if not refund_flags[idx] and core_keys.loc[idx]:
            positive_merchants.append((core_keys.loc[idx], row["Category"], row["SubCategory"], row["IsFixed"]))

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
