import json
from pathlib import Path
import streamlit as st

from core.categoriser import categorise_transactions
from core.normaliser import normalise_ledgers
from core.sample_data import load_demo_dataset
from core.validator import validate_uploaded_files
from ui.components import render_floating_error, render_footer, render_header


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


def render_page1(reset_callback):
    render_header(
        "Combine and analyse transactions across multiple credit and debit cards in one unified ledger."
    )

    if st.session_state.get("error_message"):
        render_floating_error()

    st.info(
        "**Privacy note:** The app collects no personal data. Everything stays in the browser and clears on refresh or close."
    )

    st.write("")
    demo_city_preview, demo_state_preview, demo_filenames, demo_months = _get_demo_metadata()
    col_demo, col_setup = st.columns([1, 1], gap="large")

    # Left: Balanced Sample Demo Preview (auto-filled from sample_data.py)
    with col_demo:
        with st.container(border=True):
            st.subheader("Explore Sample")
            st.caption(f"Preview a pre-loaded {demo_months}-month multi-card ledger with one click.")

            d_state, d_city = st.columns(2)
            with d_state:
                st.markdown("Home State")
                st.selectbox("Demo State", [demo_state_preview], disabled=True, label_visibility="collapsed")
            with d_city:
                st.markdown("Home City")
                st.selectbox("Demo City", [demo_city_preview], disabled=True, label_visibility="collapsed")

            st.write("")
            st.markdown(f"Included Sample Card CSVs ({len(demo_filenames)} files)")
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
                st.session_state["home_city"] = demo_city
                st.session_state["home_state"] = demo_state
                st.session_state["demo_previews"] = demo_previews
                st.session_state["page"] = 3
                st.rerun()

    # Right: Combined Location + CSV Upload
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
            st.caption("Select your home location and upload your card CSV exports.")

            states_map, cities_by_state = _get_us_states_and_cities()
            us_states = [""] + list(states_map.keys())

            c_state, c_city = st.columns(2)
            with c_state:
                st.markdown("Home State <span style='color: #DC2626;'>*</span>", unsafe_allow_html=True)
                current_state = st.session_state.get("home_state", "")
                state_idx = us_states.index(current_state) if current_state in us_states else 0
                state = st.selectbox(
                    "State",
                    us_states,
                    index=state_idx,
                    label_visibility="collapsed",
                )

            if state != st.session_state.get("home_state", ""):
                st.session_state["home_state"] = state
                st.session_state["home_city"] = ""

            with c_city:
                st.markdown("Home City <span style='color: #DC2626;'>*</span>", unsafe_allow_html=True)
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

            st.write("")
            st.markdown(
                "Card Transactions CSV(s) <span style='color: #DC2626;'>*</span> "
                "<span style='color: #64748B; font-size: 0.85rem;'>(up to 12 months)</span>",
                unsafe_allow_html=True,
            )
            uploader_key = f"csv_uploader_{st.session_state.get('uploader_key', 0)}"
            uploaded_files = st.file_uploader(
                "Upload CSV files",
                type=None,
                accept_multiple_files=True,
                key=uploader_key,
                label_visibility="collapsed",
            )

            valid_normalised_df = None
            if uploaded_files:
                is_valid, result = validate_uploaded_files(uploaded_files)
                if not is_valid:
                    st.session_state["raw_dfs"] = []
                    st.session_state["file_count"] = 0
                    if st.session_state.get("error_message") != result:
                        st.session_state["error_message"] = result
                        st.rerun()
                else:
                    st.session_state["error_message"] = None
                    st.session_state["is_demo"] = False
                    st.session_state.pop("demo_previews", None)
                    st.session_state["raw_dfs"] = result
                    st.session_state["file_count"] = len(uploaded_files)

                    valid_normalised_df = normalise_ledgers(result)
                    min_dt, max_dt, num_months = _summarize_upload_dates(valid_normalised_df)
                    st.caption(
                        f"✅ **{len(uploaded_files)} file(s) ready** · "
                        f"{min_dt.strftime('%d %b %Y')} to {max_dt.strftime('%d %b %Y')} ({num_months} months)"
                    )
            else:
                st.session_state["raw_dfs"] = []
                st.session_state["file_count"] = 0

            st.write("")
            btn_col1, btn_col2 = st.columns([1, 2])
            with btn_col1:
                if st.button("Clear", width="stretch"):
                    reset_callback()
                    st.rerun()
            with btn_col2:
                ready = (
                    bool(st.session_state["home_city"])
                    and bool(st.session_state["home_state"])
                    and valid_normalised_df is not None
                )
                if st.button("Generate Ledger", type="primary", disabled=not ready, width="stretch"):
                    categorised_df = categorise_transactions(
                        valid_normalised_df,
                        home_city=st.session_state["home_city"],
                        home_state=st.session_state["home_state"],
                    )
                    st.session_state["ledger_df"] = categorised_df
                    st.session_state["page"] = 3
                    st.rerun()

    st.write("")
    with st.container(border=True):
        st.markdown(
            "**To get transactions:** Open each credit or debit card portal, select transactions, "
            "choose a date range (up to 12 months), and download as CSV. Upload one or multiple files together."
        )

    render_footer()
