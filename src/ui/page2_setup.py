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


def render_page2(reset_callback):
    render_header()

    states_map, cities_by_state = _get_us_states_and_cities()
    us_states = [""] + list(states_map.keys())

    st.markdown("<span style='color: #DC2626; font-weight: bold;'>* Required</span>", unsafe_allow_html=True)

    # 1. Location (State first so City auto-populates)
    st.subheader("1. Location")
    col_state, col_city = st.columns(2)

    with col_state:
        st.markdown("State <span style='color: #DC2626;'>*</span>", unsafe_allow_html=True)
        current_state = st.session_state.get("home_state", "")
        state_idx = us_states.index(current_state) if current_state in us_states else 0
        state = st.selectbox(
            "State",
            us_states,
            index=state_idx,
            label_visibility="collapsed",
        )

    # Reset city if the user switches to a different state
    if state != st.session_state.get("home_state", ""):
        st.session_state["home_state"] = state
        st.session_state["home_city"] = ""

    with col_city:
        st.markdown("City <span style='color: #DC2626;'>*</span>", unsafe_allow_html=True)
        if state:
            state_code = states_map[state]
            city_options = [""] + cities_by_state.get(state_code, []) + ["Other (type manually)"]
            current_city = st.session_state.get("home_city", "")

            if current_city in city_options:
                city_idx = city_options.index(current_city)
            elif current_city:
                city_idx = city_options.index("Other (type manually)")
            else:
                city_idx = 0

            selected_city = st.selectbox(
                "City",
                city_options,
                index=city_idx,
                label_visibility="collapsed",
            )

            if selected_city == "Other (type manually)":
                manual_city = st.text_input(
                    "Enter city name",
                    value=current_city if current_city not in city_options else "",
                    placeholder="e.g. Smallville",
                    label_visibility="collapsed",
                )
                home_city = manual_city.strip().title()
            else:
                home_city = selected_city
        else:
            st.selectbox(
                "City",
                ["Select a state first..."],
                disabled=True,
                label_visibility="collapsed",
            )
            home_city = ""

    st.session_state["home_city"] = home_city

    normalised_df = normalise_ledgers(st.session_state["raw_dfs"])
    dates = normalised_df["Date"]
    ym = dates.dt.to_period("M")
    month_counts = ym.value_counts().sort_index()
    active_months = month_counts.index

    if len(active_months) == 13 and (dates.max() - dates.min()).days <= 366:
        if month_counts.iloc[0] <= 3:
            active_months = active_months[1:]
        elif month_counts.iloc[-1] <= 3:
            active_months = active_months[:-1]

    header_dates = dates[ym.isin(active_months)]
    min_dt = header_dates.min().date() if not header_dates.empty else dates.min().date()
    max_dt = header_dates.max().date() if not header_dates.empty else dates.max().date()
    num_months = max(1, len(active_months))

    # 2. Upload Details
    st.subheader("2. Upload Details")
    with st.container(border=True):
        st.write(f"**Files uploaded:** {st.session_state['file_count']} files")
        st.write(f"**Date range:** {min_dt.strftime('%d %b %Y')} to {max_dt.strftime('%d %b %Y')} ({num_months} months)")

    st.write("")
    col_left, _, col_right = st.columns([1, 2, 1])
    with col_left:
        if st.button("Start Over", width="stretch"):
            reset_callback()
            st.rerun()

    with col_right:
        ready = bool(st.session_state["home_city"]) and bool(st.session_state["home_state"])
        if st.button("Generate Ledger", type="primary", disabled=not ready, width="stretch"):
            categorised_df = categorise_transactions(
                normalised_df,
                home_city=st.session_state["home_city"],
                home_state=st.session_state["home_state"],
            )
            st.session_state["ledger_df"] = categorised_df
            st.session_state["page"] = 3
            st.rerun()

    render_footer()
