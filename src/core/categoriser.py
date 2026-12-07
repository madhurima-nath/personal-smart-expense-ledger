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

        @staticmethod
        def WRatio(a: str, b: str) -> float:
            return max(
                SequenceMatcher(None, a, b).ratio() * 100,
                _FallbackFuzz.token_set_ratio(a, b),
            )

    fuzz = _FallbackFuzz()


def _load_geo_data():
    data_dir = Path(__file__).resolve().parent.parent / "data"
    cities_file = data_dir / "cities5000.json"
    states_file = data_dir / "us_states.json"
    countries_file = data_dir / "countries.json"
    if cities_file.exists() and countries_file.exists():
        cities = json.loads(cities_file.read_text(encoding="utf-8"))
        states = json.loads(states_file.read_text(encoding="utf-8")) if states_file.exists() else {}
        countries = json.loads(countries_file.read_text(encoding="utf-8"))
        return cities, states, countries
    import geonamescache
    gc = geonamescache.GeonamesCache(min_city_population=5000)
    return gc.get_cities(), gc.get_us_states(), gc.get_countries()


_all_cities, _raw_us_states, _raw_countries = _load_geo_data()

# Build universal lookup maps for all countries (ISO-2, ISO-3, and full names)
_country_alias_to_iso2 = {}
for iso2, info in _raw_countries.items():
    code2 = iso2.strip().upper()
    _country_alias_to_iso2[code2.lower()] = code2
    if info.get("name"):
        _country_alias_to_iso2[info["name"].strip().lower()] = code2
    if info.get("iso3"):
        _country_alias_to_iso2[info["iso3"].strip().lower()] = code2
_country_alias_to_iso2.update({"uk": "GB", "usa": "US", "uae": "AE"})

_country_tokens_re = re.compile(
    r"\b(" + "|".join(re.escape(t) for t in sorted(_country_alias_to_iso2.keys(), key=len, reverse=True) if len(t) >= 2) + r")\s*$"
)

# Universal region/admin1 lookup (maps state/province names & codes per country_code)
_admin1_by_country = {}
for iso2, info in _raw_us_states.items():
    _admin1_by_country.setdefault("US", {})[iso2.lower()] = iso2.upper()
    _admin1_by_country.setdefault("US", {})[info["name"].strip().lower()] = iso2.upper()

for c in _all_cities.values():
    cc = c.get("countrycode", "").upper()
    adm = str(c.get("admin1code", "")).strip()
    if cc and adm:
        _admin1_by_country.setdefault(cc, {})[adm.lower()] = adm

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
    "st louis": "st. louis",
    "saint louis": "st. louis",
}


def _haversine_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r_miles = 3958.8
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * r_miles * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _resolve_country_code(country_str: str) -> str:
    if not country_str:
        return ""
    return _country_alias_to_iso2.get(country_str.strip().lower(), "")


def _lookup_city_coords(city_name: str, region_code: str, country_code: str):
    city_l = _city_aliases.get(city_name.strip().lower(), city_name.strip().lower())
    candidates = [
        c for c in _all_cities.values()
        if (not country_code or c["countrycode"] == country_code)
        and (not region_code or str(c.get("admin1code", "")).upper() == region_code.upper())
        and c["name"].strip().lower() == city_l
    ]
    if candidates:
        best = max(candidates, key=lambda c: c.get("population", 0))
        return best["latitude"], best["longitude"]
    return None


def _find_home_coords(home_city: str, home_region: str, home_country: str):
    country_code = _resolve_country_code(home_country)
    region_map = _admin1_by_country.get(country_code, {})
    region_code = region_map.get(home_region.strip().lower(), home_region.strip().upper()) if home_region else ""

    coords = _lookup_city_coords(home_city, region_code, country_code)
    if coords:
        return coords[0], coords[1], country_code, region_code

    # Fallback: match city in home_country without region filter
    coords = _lookup_city_coords(home_city, "", country_code)
    if coords:
        return coords[0], coords[1], country_code, region_code

    # Final fallback: largest city in home_country
    country_cities = [c for c in _all_cities.values() if c["countrycode"] == country_code]
    if country_cities:
        best = max(country_cities, key=lambda c: c.get("population", 0))
        return best["latitude"], best["longitude"], country_code, region_code
    return None


def _build_global_city_index():
    """Indexes major global cities (pop >= 50k) by lowercase name -> list of (country_code, admin1, lat, lon, pop)."""
    index = {}
    for c in _all_cities.values():
        if c.get("population", 0) < 50000:
            continue
        name_l = c["name"].strip().lower()
        index.setdefault(name_l, []).append(
            (c["countrycode"], str(c.get("admin1code", "")), c["latitude"], c["longitude"], c.get("population", 0))
        )
    return index


_global_city_index = _build_global_city_index()


def _extract_distance_miles(desc_lower: str, home_info):
    """
    Universally parses trailing location blocks (global country codes/names, postal codes, regions, and cities)
    without hardcoding US-only formats or scanning arbitrary words inside merchant names.
    """
    if not home_info:
        return None
    home_lat, home_lon, home_cc, _ = home_info

    cleaned = re.sub(r"\(\s*(?:return|refund|credit|reversal)\s*\)", " ", desc_lower)
    # Strip trailing postal codes (numeric 4-6 digits, ZIP+4, or alphanumeric like SW1A 1AA / M5V 2T6)
    cleaned = re.sub(r"\b[a-z]{1,2}\d[a-z\d]?\s*\d[a-z]{2}\b", " ", cleaned)
    cleaned = re.sub(r"\b\d{4,6}(?:-\d{4})?\b", " ", cleaned)

    # 1. Detect explicit trailing country token anywhere in the world
    target_cc = home_cc
    m_country = _country_tokens_re.search(cleaned.strip())
    if m_country:
        detected_cc = _country_alias_to_iso2.get(m_country.group(1).strip().lower())
        if detected_cc:
            target_cc = detected_cc
            cleaned = cleaned[: m_country.start()].strip()

    # 2. Extract trailing region/state code if valid for target_cc
    target_region = ""
    region_map = _admin1_by_country.get(target_cc, {})
    m_reg = re.search(r"\b([a-z]{2,3})\s*$", cleaned)
    if m_reg and m_reg.group(1) in region_map:
        target_region = region_map[m_reg.group(1)]
        cleaned = cleaned[: m_reg.start()].strip()

    # 3. Match trailing 1-3 word city token against global city index for target_cc (and target_region if present)
    tokens = re.findall(r"[a-z\.]+", cleaned)
    for n in (3, 2, 1):
        if len(tokens) < n:
            continue
        candidate_raw = " ".join(tokens[-n:]).strip(".")
        candidate_city = _city_aliases.get(candidate_raw, candidate_raw)
        entries = _global_city_index.get(candidate_city, [])
        if not entries:
            continue

        # Require either an explicit country/region anchor OR a non-home country match to avoid merchant false positives
        if not m_country and not target_region:
            continue

        matched = [
            e for e in entries
            if e[0] == target_cc and (not target_region or e[1].upper() == target_region.upper())
        ]
        if matched:
            best = max(matched, key=lambda x: x[4])
            return _haversine_miles(home_lat, home_lon, best[2], best[3])

    # 4. If a foreign country token was explicitly present (e.g. "... TOKYO JP" or "... PARIS FR")
    if m_country and target_cc != home_cc:
        country_cities = [c for c in _all_cities.values() if c["countrycode"] == target_cc]
        if country_cities:
            best = max(country_cities, key=lambda c: c.get("population", 0))
            return _haversine_miles(home_lat, home_lon, best["latitude"], best["longitude"])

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
    "fast food": ("Restaurants & Dining", "Restaurants & Dining"),
    "coffee": ("Restaurants & Dining", "Restaurants & Dining"),
    "grocer": ("Groceries", "Groceries"),
    "groceries": ("Groceries", "Groceries"),
    "supermarket": ("Groceries", "Groceries"),
    "annual fee": ("Fees & Misc", "Fees & Misc"),
    "membership fee": ("Fees & Misc", "Fees & Misc"),
    "fees & adjustments": ("Fees & Misc", "Fees & Misc"),
    "fee": ("Fees & Misc", "Fees & Misc"),
    "insurance": ("Fees & Misc", "Fees & Misc"),
    "subscription": ("Subscriptions & Installments", "Subscriptions & Memberships"),
    "membership": ("Subscriptions & Installments", "Subscriptions & Memberships"),
    "gas": ("Transportation", "Gas & Car Insurance"),
    "fuel": ("Transportation", "Gas & Car Insurance"),
    "automotive": ("Transportation", "Gas & Car Insurance"),
    "transportation": ("Transportation", "Public Transit"),
    "transit": ("Transportation", "Public Transit"),
    "parking": ("Transportation", "Gas & Car Insurance"),
    "entertainment": ("Shopping", "Entertainment"),
    "arts": ("Shopping", "Entertainment"),
    "recreation": ("Shopping", "Entertainment"),
    "health": ("Shopping", "Health & Medical"),
    "health & wellness": ("Shopping", "Health & Medical"),
    "medical": ("Shopping", "Health & Medical"),
    "pharmacy": ("Shopping", "Health & Medical"),
    "bills & utilities": ("Housing & Utilities", "Utilities"),
    "bills and utilities": ("Housing & Utilities", "Utilities"),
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
    "personal": ("Shopping", "Shopping"),
    "personal care": ("Shopping", "Shopping"),
    "services": ("Shopping", "Shopping"),
    "professional services": ("Shopping", "Shopping"),
    "education": ("Shopping", "Shopping"),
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
    "uncategorized",
}

concept_keywords = {
    ("Fees & Misc", "Fees & Misc"): [
        "annual fee", "membership fee", "annual membership", "card fee",
        "foreign transaction fee", "late fee", "overdraft", "interest",
        "insurance", "postage", "shipping", "tax", "dmv", "fine", "penalty",
        "atm", "wire", "venmo", "zelle", "paypal", "cash app"
    ],
    ("Transportation", "Public Transit"): [
        "metro", "subway", "transit", "rail", "commuter", "bus", "ferry", "tram", "underground", "train"
    ],
    ("Transportation", "Rideshare"): [
        "rideshare", "taxi", "cab", "uber", "lyft", "bolt", "grab", "ola", "didi", "cabify"
    ],
    ("Transportation", "Gas & Car Insurance"): [
        "gas station", "fuel", "petrol", "parking", "garage", "toll", "car insurance", "auto insurance"
    ],
    ("Travel & Vacation", "Travel & Vacation"): [
        "airline", "airlines", "airways", "airport", "hotel", "lodging", "resort", "car rental", "cruise", "hostel"
    ],
    ("Housing & Utilities", "Housing"): [
        "rent", "apartment", "mortgage"
    ],
    ("Housing & Utilities", "Utilities"): [
        "electric bill", "electricity", "water bill", "gas utility", "internet", "wireless", "telecom", "broadband"
    ],
    ("Groceries", "Groceries"): [
        "grocery", "groceries", "supermarket", "supermkt", "hypermarket", "produce", "butcher", "greengrocer", "food mart", "fresh market"
    ],
    ("Restaurants & Dining", "Restaurants & Dining"): [
        "restaurant", "cafe", "coffee", "bakery", "bistro", "diner", "pizza",
        "sushi", "ramen", "kitchen", "grill", "tavern", "bagel", "deli", "eatery", "tst"
    ],
    ("Subscriptions & Installments", "Subscriptions & Memberships"): [
        "subscription", "membership", "recurring"
    ],
    ("Subscriptions & Installments", "Installments & Interest"): [
        "installment"
    ],
    ("Shopping", "Entertainment"): [
        "concert", "opera", "symphony", "philharmonic", "ballet", "theatre",
        "theater", "cinema", "museum", "gallery", "festival", "tickets", "box office"
    ],
    ("Shopping", "Health & Medical"): [
        "pharmacy", "drugstore", "chemist", "dental", "dentist", "medical", "hospital",
        "clinic", "urgent care", "optometry", "vision", "doctor"
    ],
}

fixed_subcategories = {
    "housing",
    "utilities",
    "subscriptions & memberships",
    "installments & interest",
}

def _clean_merchant_core(desc: str) -> str:
    """Extracts core merchant identity universally by stripping return tags, postal codes, country tokens, and digits."""
    s = str(desc).lower()
    s = re.sub(r"\(\s*(?:return|refund|credit|reversal)\s*\)", " ", s)
    s = re.sub(r"\b(?:return|refund|reversal)\b", " ", s)
    s = re.sub(r"\b[a-z]{1,2}\d[a-z\d]?\s*\d[a-z]{2}\b", " ", s)
    s = _country_tokens_re.sub(" ", s)
    s = re.sub(r"\d+", " ", s)
    s = re.sub(r"[_\-*/]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _match_bank_category(bank_cat_lower: str):
    """Exact + word-boundary + fuzzy matches bank-supplied category against bank_category_map."""
    if not bank_cat_lower:
        return None
    if any(bank_cat_lower == v or v in bank_cat_lower.split() for v in vague_bank_categories):
        return None

    if bank_cat_lower in bank_category_map:
        return bank_category_map[bank_cat_lower]

    for bank_kw, mapped_pair in bank_category_map.items():
        if re.search(r"\b" + re.escape(bank_kw) + r"\b", bank_cat_lower):
            return mapped_pair

    best_score = 0
    best_pair = None
    for bank_kw, mapped_pair in bank_category_map.items():
        score = fuzz.WRatio(bank_kw, bank_cat_lower)
        if score > best_score and score >= 82:
            best_score = score
            best_pair = mapped_pair
    return best_pair


def _match_concept_keywords(desc_lower: str):
    """Word-boundary + fuzzy matching on separator-normalized transaction descriptions."""
    normalized_desc = re.sub(r"[_\-*/]+", " ", desc_lower)

    for (cat, subcat), keywords in concept_keywords.items():
        for kw in keywords:
            if re.search(r"\b" + re.escape(kw) + r"\b", normalized_desc):
                return cat, subcat

    best_score = 0
    best_pair = None
    for (cat, subcat), keywords in concept_keywords.items():
        for kw in keywords:
            if len(kw) < 5:
                continue
            score = fuzz.partial_ratio(kw, normalized_desc)
            if score > best_score and score >= 88:
                best_score = score
                best_pair = (cat, subcat)
    return best_pair


def _build_consensus_map(df: pd.DataFrame) -> dict:
    """Propagates specific BankCategory matches (e.g. Groceries) across cards for the same cleaned merchant."""
    specific_buckets = {
        "Groceries",
        "Restaurants & Dining",
        "Transportation",
        "Housing & Utilities",
        "Subscriptions & Installments",
    }
    votes = {}
    for _, row in df[df["Amount"] > 0].iterrows():
        core = _clean_merchant_core(row["Description"])
        if len(core) < 3:
            continue
        bank_cat = str(row.get("BankCategory", "")).strip().lower()
        mapped = _match_bank_category(bank_cat)
        if mapped and mapped[0] in specific_buckets:
            votes.setdefault(core, []).append(mapped)

    consensus = {}
    for core, pairs in votes.items():
        consensus[core] = max(set(pairs), key=pairs.count)
    return consensus

def _match_consensus(core_merch: str, consensus_map: dict):
    """Exact + fuzzy matches a cleaned merchant against cross-card consensus categories."""
    if not core_merch or not consensus_map:
        return None
    if core_merch in consensus_map:
        return consensus_map[core_merch]

    best_score = 0
    best_pair = None
    for known_merch, mapped_pair in consensus_map.items():
        score = fuzz.token_set_ratio(core_merch, known_merch)
        if score > best_score and score >= 82:
            best_score = score
            best_pair = mapped_pair
    return best_pair

def _detect_transit_merchants(df: pd.DataFrame) -> set:
    """Identifies local public transit agencies globally via 2+ small fares (<= $20) under Travel/Utilities/Misc."""
    temp = df[df["Amount"] > 0].copy()
    if temp.empty:
        return set()
    temp["CleanMerch"] = temp["Description"].map(_clean_merchant_core)
    transit_merchants = set()

    for merch, grp in temp.groupby("CleanMerch"):
        if len(merch) < 2 or len(grp) < 2:
            continue
        if grp["Amount"].median() > 10.0:
            continue
        if _match_concept_keywords(merch) in {("Transportation", "Rideshare"), ("Transportation", "Car, Gas & Insurance")}:
            continue
        mapped_cats = {
            (_match_bank_category(str(bc).strip().lower()) or ("Fees & Misc", "Fees & Misc"))[0]
            for bc in grp["BankCategory"].fillna("")
        }
        if mapped_cats.issubset({"Travel & Vacation", "Housing & Utilities", "Fees & Misc"}):
            transit_merchants.add(merch)

    return transit_merchants


def _detect_recurring_merchants(df: pd.DataFrame, transit_merchants: set) -> set:
    """Identifies merchants billing the exact same positive spend amount across 2+ different months (excluding transit)."""
    temp = df[df["Amount"] > 0].copy()
    if temp.empty:
        return set()
    temp["Month"] = temp["Date"].dt.to_period("M")
    temp["CleanMerch"] = temp["Description"].map(_clean_merchant_core)
    temp["ExactAmt"] = temp["Amount"].astype(float).round(2)

    recurring = set()
    for (merch, amt), grp in temp.groupby(["CleanMerch", "ExactAmt"]):
        if not merch or amt <= 0 or merch in transit_merchants:
            continue
        if grp["Month"].nunique() >= 2:
            recurring.add(merch)

    return recurring

def categorise_transactions(
    df: pd.DataFrame,
    home_city: str,
    home_state: str = "",
    home_country: str = "United States",
) -> pd.DataFrame:
    """
    Scalable Global Priority Waterfall (expects normalised ledger where Amount > 0 is spend, Amount < 0 is refund):
    1. Behavioral Public Transit detection (2+ small fares <= $20 under Travel/Utilities/Misc -> Transportation)
    2. BankCategory (exact + fuzzy matched) + Cross-Card Consensus upgrade for generic Shopping
    3. Universal brand-free concept nouns + fuzzy description matching
    4. Default unmatched normal purchases -> Shopping (real fees/taxes/P2P stay in Fees & Misc)
    5. Refine Transportation subcategory (Rideshare / Car & Gas vs Public Transit)
    6. Exact-amount recurring subscriptions across 2+ months (only upgrades generic Shopping)
    7. Global distance travel check (>= 100 miles ONLY when BankCategory was missing/vague)
    8. Refund sync to matching positive spend row
    """
    result = df.copy().reset_index(drop=True)
    result["Date"] = pd.to_datetime(result["Date"], format="mixed")

    consensus_map = _build_consensus_map(result)
    transit_merchants = _detect_transit_merchants(result)
    recurring_merchants = _detect_recurring_merchants(result, transit_merchants)
    home_info = _find_home_coords(home_city, home_state, home_country)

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

        bank_match = _match_bank_category(bank_cat_lower)
        concept_match = _match_concept_keywords(desc_lower)
        consensus_match = _match_consensus(core_merch, consensus_map)

        # 1. Behavioral Transit rescue (catches MTA, PATH, TFL, RATP, JR, Metro fares globally)
        if core_merch in transit_merchants:
            cat, subcat = "Transportation", "Public Transit"
        # 2. Prioritize Bank Category next
        elif bank_match:
            cat, subcat = bank_match
            # If this card labeled a merchant generically ("Shopping"), check Cross-Card Consensus or Concept Nouns
            if (cat, subcat) == ("Shopping", "Shopping"):
                if consensus_match:
                    cat, subcat = consensus_match
                elif concept_match:
                    cat, subcat = concept_match
            # Rescue local Transportation when bank labels it Travel or Bills & Utilities
            elif cat in {"Travel & Vacation", "Housing & Utilities"} and concept_match and concept_match[0] == "Transportation":
                cat, subcat = concept_match
        # 3. Cross-Card Consensus or Universal Concept Nouns when BankCategory is missing/vague
        elif consensus_match:
            cat, subcat = consensus_match
        elif concept_match:
            cat, subcat = concept_match
        # 4. Unmatched normal card purchases default to Shopping
        else:
            cat, subcat = "Shopping", "Shopping"

        if concept_match == ("Fees & Misc", "Fees & Misc") and re.search(r"\b(?:annual|membership|card|late|overdraft|foreign)\s+(?:membership\s+)?fee\b", desc_lower):
            cat, subcat = "Fees & Misc", "Fees & Misc"

        # 5. Refine generic Transportation ("Public Transit") into Rideshare or Car/Gas when description specifies it
        if cat == "Transportation" and concept_match and concept_match[0] == "Transportation":
            subcat = concept_match[1]

        # 6. True Subscriptions: exact same spend amount repeated across 2+ months (never overwrites Fees & Misc)
        if is_recurring and not is_refund and cat == "Shopping":
            cat, subcat = "Subscriptions & Installments", "Subscriptions & Memberships"

        # 7. Global out-of-town travel (>= 100 miles) ONLY when BankCategory was missing/vague
        if not bank_match and not is_refund and not is_recurring and cat == "Shopping":
            dist_miles = _extract_distance_miles(desc_lower, home_info)
            if dist_miles is not None and dist_miles >= 100.0:
                cat, subcat = "Travel & Vacation", "Travel & Vacation"

        fixed = (subcat.lower() in fixed_subcategories) or (is_recurring and cat not in {"Travel & Vacation", "Transportation"})
        categories.append(cat)
        subcategories.append(subcat)
        is_fixed_flags.append(fixed)
        refund_flags.append(is_refund)

    result["Category"] = categories
    result["SubCategory"] = subcategories
    result["IsFixed"] = is_fixed_flags

    # 8. Post-pass: sync every refund/return row to its matching positive purchase
    core_keys = result["Description"].map(_clean_merchant_core)
    positive_merchants = [
        (core_keys.iloc[idx], result.iloc[idx]["Category"], result.iloc[idx]["SubCategory"], result.iloc[idx]["IsFixed"])
        for idx in range(len(result))
        if not refund_flags[idx] and core_keys.iloc[idx]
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
