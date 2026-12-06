import json
from pathlib import Path
import streamlit as st

from core.categoriser import categorise_transactions
from core.normaliser import normalise_ledgers
from ui.components import render_footer, render_header


@st.cache_data
def _get_us_states_and_cities():
    data_dir = Path(__file__).resolve().parent.parent / "data"
    cities_file = data_dir / "cities5000.json"
    states_file = data_dir / "us_states.json"

    if cities_file.exists() and states_file.exists():
        raw_cities = json.loads(cities_file.read_text(encoding="utf-8"))
        raw_states = json.loads(states_file.read_text(encoding="utf-8"))
    else:
        import geonamescache
        gc = geonamescache.GeonamesCache(min_city_population=5000)
        raw_cities = gc.get_cities()
        raw_states = gc.get_us_states()

    states = {v["name"]: k for k, v in raw_states.items()}
    cities_by_state = {code: [] for code in states.values()}

    for city in raw_cities.values():
        if city["countrycode"] == "US" and city["admin1code"] in cities_by_state:
            cities_by_state[city["admin1code"]].append((city["name"], city.get("population", 0)))

    sorted_cities = {}
    for code, items in cities_by_state.items():
        items.sort(key=lambda x: x[1], reverse=True)
        seen = set()
        sorted_cities[code] = [name for name, _ in items if not (name in seen or seen.add(name))]

    return dict(sorted(states.items())), sorted_cities
