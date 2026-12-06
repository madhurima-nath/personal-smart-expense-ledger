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
    if country_code == "US" and home_state_code in {"NY", "NJ"}:
        excluded_states.update({"NY", "NJ"})

    for c in _all_cities.values():
        if c["countrycode"] != country_code:
            continue
        if c.get("population", 0) < 25000:
            continue
        if country_code == "US" and c["admin1code"] in excluded_states:
            continue

        name_l = c["name"].strip().lower()
        if len(name_l) < 6 or name_l == home_city_l or (country_code == "US" and name_l in _nyc_metro_exclusions):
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
    "lodging": ("Travel & Vacation", "Travel & Vacation"),
    "hotel": ("Travel & Vacation", "Travel & Vacation"),
    "dining": ("Restaurants & Dining", "Restaurants & Dining"),
    "restaurant": ("Restaurants & Dining", "Restaurants & Dining"),
    "food & drink": ("Restaurants & Dining", "Restaurants & Dining"),
    "grocer": ("Groceries", "Groceries"),
    "supermarket": ("Groceries", "Groceries"),
    "subscription": ("Subscriptions & Installments", "Subscriptions & Memberships"),
    "membership": ("Subscriptions & Installments", "Subscriptions & Memberships"),
    "gas": ("Transportation", "Car, Gas & Insurance"),
    "automotive": ("Transportation", "Car, Gas & Insurance"),
    "entertainment": ("Shopping", "Entertainment"),
    "transportation": ("Transportation", "Public Transit"),
    "health": ("Shopping", "Health & Medical"),
    "medical": ("Shopping", "Health & Medical"),
    "pharmacy": ("Shopping", "Health & Medical"),
    "utilities": ("Housing & Utilities", "Utilities"),
    "phone": ("Housing & Utilities", "Utilities"),
    "internet": ("Housing & Utilities", "Utilities"),
    "fee": ("Fees & Misc", "Fees & Misc"),
}

broad_bank_categories = {
    "merchandise": ("Shopping", "Shopping"),
    "shopping": ("Shopping", "Shopping"),
    "other": ("Shopping", "Shopping"),
    "other services": ("Shopping", "Shopping"),
    "miscellaneous": ("Fees & Misc", "Fees & Misc"),
    "misc": ("Fees & Misc", "Fees & Misc"),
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
        "cta", "wmata", "mbta", "clipper", "subway", "transit", "metro", "rail", "commuter"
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
    ("Shopping", "Shopping"): [
        "tiffany", "loewe", "mytheresa", "polene", "strathberry",
        "altman luggage", "saks", "printemps", "patagonia", "cuyana",
        "sephora", "ulta", "muji", "uniqlo", "diptyque", "fueguia", "nicolai",
        "goods for the study", "amazon", "amzn", "apple store", "chillemi",
        "angelo's shoe", "new spring cleaners", "zara", "h&m", "nordstrom",
        "bloomingdale", "macy's", "nike", "lululemon", "ikea", "home depot",
        "vivaia", "rei ", "rei #"
    ],
    ("Shopping", "Entertainment"): [
        "telecharge", "carnegie hall", "lincoln center", "city center",
        "symphony space", "world music", "broadway", "amc ", "regal",
        "angelika", "ifc center", "film forum", "museum", "moma",
        "metropolitan museum", "guggenheim", "whitney", "marathon", "nyrr",
        "ticketmaster", "stubhub", "eventbrite"
    ],
    ("Shopping", "Health & Medical"): [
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
    # 1. Check specific merchant overrides first (e.g., Rideshare vs. Public Transit vs. Subscriptions)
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

    # 2. Match card-supplied Category (exact substring first, then fuzzy match)
    if bank_cat_lower:
        for bank_kw, mapped_pair in bank_category_map.items():
            if bank_kw in bank_cat_lower:
                return mapped_pair

        best_cat_score = 0
        best_cat_pair = None
        for bank_kw, mapped_pair in bank_category_map.items():
            score = fuzz.token_set_ratio(bank_kw, bank_cat_lower)
            if score > best_cat_score and score >= 80:
                best_cat_score = score
                best_cat_pair = mapped_pair
        if best_cat_pair:
            return best_cat_pair

    # 3. Direct keyword match on merchant description
    for (cat, subcat), keywords in category_keywords.items():
        if any(kw in desc_lower for kw in keywords):
            return cat, subcat

    # 4. Fuzzy fallback on merchant description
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

    # 5. Broad card category fallback ("Merchandise" / "Shopping" / "Other")
    if bank_cat_lower:
        for bank_kw, mapped_pair in broad_bank_categories.items():
            if bank_kw in bank_cat_lower or fuzz.token_set_ratio(bank_kw, bank_cat_lower) >= 80:
                return mapped_pair

    return "Fees & Misc", "Fees & Misc"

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

    if bank_cat_lower:
        for bank_kw, mapped_pair in bank_category_map.items():
            if bank_kw in bank_cat_lower:
                return mapped_pair

    for (cat, subcat), keywords in category_keywords.items():
        if any(kw in desc_lower for kw in keywords):
            return cat, subcat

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

    if bank_cat_lower:
        for bank_kw, mapped_pair in broad_bank_categories.items():
            if bank_kw in bank_cat_lower:
                return mapped_pair

    return "Fees & Misc", "Fees & Misc"


def categorise_transactions(
    df: pd.DataFrame,
    home_city: str,
    home_state: str,
    home_country: str = "United States",
) -> pd.DataFrame:
    """Applies priority waterfall categorisation: Recurrence -> Trips/Travel -> Card Category -> Keywords."""
    result = df.copy()
    result["Date"] = pd.to_datetime(result["Date"], format="mixed")
    recurring_merchants = _detect_recurring_merchants(result)
    distant_city_regex = _build_distant_city_pattern(home_city, home_state, home_country=home_country, min_miles=100.0)

    categories = []
    subcategories = []
    is_fixed_flags = []

    for _, row in result.iterrows():
        desc_lower = str(row["Description"]).lower()
        raw_bank_cat = row.get("BankCategory")
        bank_cat_lower = str(raw_bank_cat).strip().lower() if pd.notna(raw_bank_cat) else ""
        clean_merch = re.sub(r"\d+", "", desc_lower).strip()
        is_recurring = clean_merch in recurring_merchants

        is_travel_merchant = any(tm in desc_lower for tm in travel_merchants)

        is_local_transit = any(
            tok in desc_lower
            for tok in category_keywords[("Transportation", "Public Transit")]
            + category_keywords[("Transportation", "Rideshare")]
        )
        is_bank_travel = (bank_cat_lower in {"travel", "airfare", "lodging", "hotel"}) and not is_local_transit

        if (is_travel_merchant or is_bank_travel) and not is_recurring:
            cat, subcat = "Travel & Vacation", "Travel & Vacation"
        else:
            cat, subcat = _match_category(desc_lower, bank_cat_lower)
            if (cat == "Fees & Misc" or cat != "Subscriptions & Installments") and not is_recurring and distant_city_regex:
                if distant_city_regex.search(desc_lower):
                    cat, subcat = "Travel & Vacation", "Travel & Vacation"

        fixed = (subcat.lower() in fixed_subcategories) or (is_recurring and cat != "Travel & Vacation")
        categories.append(cat)
        subcategories.append(subcat)
        is_fixed_flags.append(fixed)

    result["Category"] = categories
    result["SubCategory"] = subcategories
    result["IsFixed"] = is_fixed_flags
    return result
