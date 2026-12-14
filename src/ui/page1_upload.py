import gc
import json
from pathlib import Path
import streamlit as st

from core.categoriser import categorise_transactions
from core.normaliser import normalise_ledgers
from core.sample_data import load_demo_dataset
from core.validator import validate_uploaded_files
from ui.components import render_floating_error, render_footer, render_header

_currency_symbols = {
    "USD": "$",
    "EUR": "€",
    "GBP": "£",
    "INR": "₹",
    "JPY": "¥",
    "CNY": "¥",
    "CAD": "CA$",
    "AUD": "A$",
    "SGD": "S$",
    "NZD": "NZ$",
    "HKD": "HK$",
    "KRW": "₩",
    "BRL": "R$",
    "MXN": "MX$",
    "CHF": "CHF ",
    "SEK": "SEK ",
    "NOK": "NOK ",
    "DKK": "DKK ",
}

def _resolve_currency_symbol(currency_code: str) -> str:
    code = (currency_code or "USD").strip().upper()
    return _currency_symbols.get(code, f"{code} ")

@st.cache_data
def _get_geo_lookups():
    data_dir = Path(__file__).resolve().parent.parent / "data"
    cities_file = data_dir / "cities5000.json"
    states_file = data_dir / "us_states.json"
    countries_file = data_dir / "countries.json"

    if cities_file.exists() and states_file.exists():
        raw_cities = json.loads(cities_file.read_text(encoding="utf-8"))
        raw_states = json.loads(states_file.read_text(encoding="utf-8"))
        raw_countries = json.loads(countries_file.read_text(encoding="utf-8")) if countries_file.exists() else {}
    else:
        import geonamescache
        gc_geo = geonamescache.GeonamesCache(min_city_population=5000)
        raw_cities = gc_geo.get_cities()
        raw_states = gc_geo.get_us_states()
        raw_countries = gc_geo.get_countries()

    countries_map = {}
    country_currency_map = {}
    us_display_name = None

    for code, info in raw_countries.items():
        name = info.get("name", "").strip()
        if name:
            countries_map[name] = code
            country_currency_map[name] = info.get("currencycode") or info.get("currency") or "USD"
            if code == "US":
                us_display_name = name

    us_states_map = {v["name"]: k for k, v in raw_states.items()}
    us_cities_by_state = {code: [] for code in us_states_map.values()}
    cities_by_country = {code: [] for code in countries_map.values()}

    for city in raw_cities.values():
        cc = city.get("countrycode", "")
        pop = city.get("population", 0)
        cname = city.get("name", "")
        if cc in cities_by_country:
            cities_by_country[cc].append((cname, pop))
        if cc == "US" and city.get("admin1code") in us_cities_by_state:
            us_cities_by_state[city["admin1code"]].append((cname, pop))

    def _dedup_sort(items):
        items.sort(key=lambda x: x[1], reverse=True)
        seen = set()
        return [name for name, _ in items if not (name in seen or seen.add(name))]

    sorted_us_cities = {k: _dedup_sort(v) for k, v in us_cities_by_state.items()}
    sorted_country_cities = {k: _dedup_sort(v) for k, v in cities_by_country.items()}

    other_countries = sorted([c for c in countries_map.keys() if c != us_display_name])
    ordered_countries = ([us_display_name] + other_countries) if us_display_name else other_countries
    default_country = us_display_name or (ordered_countries[0] if ordered_countries else "")

    return (
        ordered_countries,
        countries_map,
        country_currency_map,
        dict(sorted(us_states_map.items())),
        sorted_us_cities,
        sorted_country_cities,
        default_country,
    )

def _summarize_upload_dates(normalised_df):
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
    return min_dt, max_dt, num_months

@st.cache_data
def _get_demo_metadata():
    demo_df, d_city, d_state, d_previews = load_demo_dataset()
    filenames = (
        list(d_previews.keys())
        if d_previews
        else sorted(demo_df["SourceFile"].dropna().unique().tolist())
    )
    _, _, d_months = _summarize_upload_dates(demo_df)
    return d_city, d_state, filenames, d_months

def _on_country_change():
    st.session_state["home_country"] = st.session_state["country_select"]
    st.session_state["home_state"] = ""
    st.session_state["home_city"] = ""

def _on_state_change():
    st.session_state["home_state"] = st.session_state["state_select"]
    st.session_state["home_city"] = ""

def _clear_rejected_uploads():
    """Resets the file uploader widget and clears rejected upload errors without wiping location selections."""
    st.session_state["uploader_key"] = st.session_state.get("uploader_key", 0) + 1
    st.session_state["error_message"] = None
    st.session_state["file_count"] = 0
    st.session_state.pop("_last_upload_sig", None)
    st.session_state.pop("_last_upload_valid", None)
    st.session_state.pop("_cached_normalised_df", None)
    gc.collect()


def render_page1(reset_callback):
    render_header(
        "Combine and analyse transactions across multiple credit and debit cards in one unified ledger."
    )

    if st.session_state.get("error_message"):
        render_floating_error()

    st.info(
        "**Privacy note:** The app collects no personal data. Everything stays in temporary browser session memory and clears automatically after 5 minutes of inactivity or on refresh/close."
    )

    st.write("")
    (
        ordered_countries,
        countries_map,
        country_currency_map,
        us_states_map,
        sorted_us_cities,
        sorted_country_cities,
        default_country,
    ) = _get_geo_lookups()

    demo_city_preview, demo_state_preview, demo_filenames, demo_months = _get_demo_metadata()
    col_demo, col_setup = st.columns([1, 1], gap="large")

    # Left: Balanced Sample Demo Preview
    with col_demo:
        with st.container(border=True):
            st.subheader("Explore Sample")
            st.caption(f"Preview a pre-loaded {demo_months}-month multi-card ledger with one click.")

            d_country, d_state, d_city = st.columns(3)
            with d_country:
                st.markdown("Country")
                st.selectbox("Demo Country", [default_country], disabled=True, label_visibility="collapsed")
            with d_state:
                st.markdown("State")
                st.selectbox("Demo State", [demo_state_preview], disabled=True, label_visibility="collapsed")
            with d_city:
                st.markdown("City")
                st.selectbox("Demo City", [demo_city_preview], disabled=True, label_visibility="collapsed")

            st.write("")
            st.markdown(f"Included Sample Card Files ({len(demo_filenames)} files)")
            files_html = "<br>".join(f"📄 <strong>{fname}</strong>" for fname in demo_filenames)
            st.markdown(
                f"""
                <div style="border: 1px solid rgba(148, 163, 184, 0.35); border-radius: 8px; padding: 0.55rem 0.85rem; font-size: 0.85rem; line-height: 1.65;">
                    {files_html}
                </div>
                """,
                unsafe_allow_html=True,
            )

            st.write("")
            if st.button("Demo Expense Ledger", width="stretch"):
                demo_df, demo_city, demo_state, demo_previews = load_demo_dataset()
                st.session_state["is_demo"] = True
                st.session_state["ledger_df"] = demo_df
                st.session_state["home_country"] = default_country
                st.session_state["home_city"] = demo_city
                st.session_state["home_state"] = demo_state
                st.session_state["currency_symbol"] = "$"
                st.session_state["demo_previews"] = demo_previews
                st.session_state["page"] = 2
                st.rerun()

    # Right: Combined Location + File Upload
    with col_setup:
        with st.container(border=True):
            hdr_left, hdr_right = st.columns([3, 1])
            with hdr_left:
                st.subheader("Build Your Ledger")
            with hdr_right:
                st.markdown(
                    "<div style='text-align: right; padding-top: 0.6rem; color: #EF4444; font-size: 0.85rem; font-weight: 600;'>* Required</div>",
                    unsafe_allow_html=True,
                )
            st.caption("Select your home location and upload your card CSV or Excel exports.")

            current_country = st.session_state.get("home_country") or default_country
            if current_country not in countries_map:
                current_country = default_country
            st.session_state["home_country"] = current_country

            country_code = countries_map.get(current_country, "US")
            is_us = country_code == "US"
            country_idx = ordered_countries.index(current_country) if current_country in ordered_countries else 0

            if is_us:
                c_country, c_state, c_city = st.columns([1.1, 1, 1.1])
            else:
                c_country, c_city = st.columns([1, 1.2])
                c_state = None

            with c_country:
                st.markdown("Country <span style='color: #DC2626;'>*</span>", unsafe_allow_html=True)
                country = st.selectbox(
                    "Country",
                    ordered_countries,
                    index=country_idx,
                    key="country_select",
                    on_change=_on_country_change,
                    label_visibility="collapsed",
                )

            if is_us and c_state is not None:
                us_states = [""] + list(us_states_map.keys())
                with c_state:
                    st.markdown("State <span style='color: #DC2626;'>*</span>", unsafe_allow_html=True)
                    current_state = st.session_state.get("home_state", "")
                    state_idx = us_states.index(current_state) if current_state in us_states else 0
                    state = st.selectbox(
                        "State",
                        us_states,
                        index=state_idx,
                        key="state_select",
                        on_change=_on_state_change,
                        label_visibility="collapsed",
                    )
            else:
                state = ""
                st.session_state["home_state"] = ""

            with c_city:
                st.markdown("City <span style='color: #DC2626;'>*</span>", unsafe_allow_html=True)
                if is_us and not state:
                    st.selectbox(
                        "City",
                        ["Select state first..."],
                        disabled=True,
                        label_visibility="collapsed",
                    )
                    home_city = ""
                else:
                    state_code = us_states_map.get(state, "")
                    raw_city_list = (
                        sorted_us_cities.get(state_code, [])
                        if is_us
                        else sorted_country_cities.get(country_code, [])
                    )
                    city_options = [""] + raw_city_list + ["Other (type manually)"]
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
                            placeholder="Enter city name",
                            label_visibility="collapsed",
                        )
                        home_city = manual_city.strip().title()
                    else:
                        home_city = selected_city

            active_code = country_currency_map.get(country, "USD")
            active_sym = _resolve_currency_symbol(active_code).strip()
            st.caption(
                f"Display currency: **{active_code} ({active_sym})** — amounts are formatted as-is from your file without exchange-rate conversion."
            )

            st.session_state["home_city"] = home_city

            st.write("")
            st.markdown(
                "Card Transactions CSV / Excel <span style='color: #DC2626;'>*</span> "
                "<span style='color: #64748B; font-size: 0.85rem;'>(up to 12 months)</span>",
                unsafe_allow_html=True,
            )
            uploader_key = f"csv_uploader_{st.session_state.get('uploader_key', 0)}"
            uploaded_files = st.file_uploader(
                "Upload CSV or Excel files",
                type=["csv", "xls", "xlsx"],
                accept_multiple_files=True,
                key=uploader_key,
                label_visibility="collapsed",
            )

            valid_normalised_df = None
            if uploaded_files:
                upload_sig = (tuple((f.name, f.size) for f in uploaded_files), is_us)
                if st.session_state.get("_last_upload_sig") != upload_sig:
                    is_valid, result = validate_uploaded_files(uploaded_files, dayfirst=(not is_us))
                    st.session_state["_last_upload_sig"] = upload_sig
                    st.session_state["_last_upload_valid"] = is_valid
                    if is_valid:
                        st.session_state["error_message"] = None
                        st.session_state["is_demo"] = False
                        st.session_state.pop("demo_previews", None)
                        st.session_state["file_count"] = len(uploaded_files)
                        st.session_state["_cached_normalised_df"] = normalise_ledgers(result)
                        del result
                        gc.collect()
                    else:
                        st.session_state["file_count"] = 0
                        st.session_state["_cached_normalised_df"] = None
                        if st.session_state.get("error_message") != result:
                            st.session_state["error_message"] = result
                            st.rerun()

                if st.session_state.get("_last_upload_valid"):
                    resolved_code = country_currency_map.get(country, "USD")
                    sym = _resolve_currency_symbol(resolved_code)
                    st.session_state["currency_symbol"] = sym

                    valid_normalised_df = st.session_state.get("_cached_normalised_df")
                    min_dt, max_dt, num_months = _summarize_upload_dates(valid_normalised_df)
                    st.caption(
                        f"✅ **{len(uploaded_files)} file(s) ready** · Shown in **{resolved_code} ({sym.strip()})** (no FX conversion) · "
                        f"{min_dt.strftime('%d %b %Y')} to {max_dt.strftime('%d %b %Y')} ({num_months} months)"
                    )
                elif st.session_state.get("error_message"):
                    st.warning(f"⚠️ {st.session_state['error_message']}")
                    st.button(
                        "🔄 Fix / Re-upload Files",
                        on_click=_clear_rejected_uploads,
                        width="stretch",
                    )
            else:
                st.session_state["file_count"] = 0
                st.session_state.pop("_last_upload_sig", None)
                st.session_state.pop("_last_upload_valid", None)
                st.session_state.pop("_cached_normalised_df", None)
                if st.session_state.get("error_message"):
                    st.session_state["error_message"] = None

            st.write("")
            btn_col1, btn_col2 = st.columns([1, 2])
            with btn_col1:
                st.button("Clear", on_click=reset_callback, width="stretch")
            with btn_col2:
                location_ready = bool(st.session_state["home_city"]) and (not is_us or bool(st.session_state["home_state"]))
                ready = location_ready and valid_normalised_df is not None
                if st.button("Generate Ledger", type="primary", disabled=not ready, width="stretch"):
                    categorised_df = categorise_transactions(
                        valid_normalised_df,
                        home_city=st.session_state["home_city"],
                        home_state=st.session_state["home_state"],
                        home_country=st.session_state["home_country"],
                    )
                    st.session_state["ledger_df"] = categorised_df
                    st.session_state.pop("_cached_normalised_df", None)
                    gc.collect()
                    st.session_state["page"] = 2
                    st.rerun()

    st.write("")
    with st.container(border=True):
        st.markdown(
            "**To get transactions:** Open each credit or debit card portal, select transactions, "
            "choose a date range (up to 12 months), and download as CSV or Excel (.xls/.xlsx). Upload one or multiple files together."
        )

    render_footer()
