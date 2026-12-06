import streamlit as st

from core.categoriser import categorise_transactions
from core.normaliser import normalise_ledgers
from ui.components import render_footer, render_header

us_states = [
    "",
    "Alabama",
    "Alaska",
    "Arizona",
    "Arkansas",
    "California",
    "Colorado",
    "Connecticut",
    "Delaware",
    "District of Columbia",
    "Florida",
    "Georgia",
    "Hawaii",
    "Idaho",
    "Illinois",
    "Indiana",
    "Iowa",
    "Kansas",
    "Kentucky",
    "Louisiana",
    "Maine",
    "Maryland",
    "Massachusetts",
    "Michigan",
    "Minnesota",
    "Mississippi",
    "Missouri",
    "Montana",
    "Nebraska",
    "Nevada",
    "New Hampshire",
    "New Jersey",
    "New Mexico",
    "New York",
    "North Carolina",
    "North Dakota",
    "Ohio",
    "Oklahoma",
    "Oregon",
    "Pennsylvania",
    "Rhode Island",
    "South Carolina",
    "South Dakota",
    "Tennessee",
    "Texas",
    "Utah",
    "Vermont",
    "Virginia",
    "Washington",
    "West Virginia",
    "Wisconsin",
    "Wyoming",
]

def _format_city():
    raw_city = st.session_state.get("city_input", "")
    st.session_state["home_city"] = raw_city.strip().title()
    st.session_state["city_input"] = st.session_state["home_city"]

def render_page2(reset_callback):
    render_header()

    if "city_input" not in st.session_state:
        st.session_state["city_input"] = st.session_state.get("home_city", "")

    st.markdown("<span style='color: #DC2626; font-weight: bold;'>* Required</span>", unsafe_allow_html=True)

    # 1. Location
    st.subheader("1. Location")
    col_city, col_state = st.columns(2)
    with col_city:
        st.markdown("City <span style='color: #DC2626;'>*</span>", unsafe_allow_html=True)
        st.text_input(
            "City",
            key="city_input",
            placeholder="e.g. New York",
            on_change=_format_city,
            label_visibility="collapsed",
        )
    with col_state:
        st.markdown("State <span style='color: #DC2626;'>*</span>", unsafe_allow_html=True)
        state_idx = us_states.index(st.session_state["home_state"]) if st.session_state["home_state"] in us_states else 0
        state = st.selectbox(
            "State",
            us_states,
            index=state_idx,
            label_visibility="collapsed",
        )

    st.session_state["home_city"] = st.session_state.get("city_input", "").strip().title()
    st.session_state["home_state"] = state

    normalised_df = normalise_ledgers(st.session_state["raw_dfs"])
    min_dt = normalised_df["Date"].min().date()
    max_dt = normalised_df["Date"].max().date()

    # 2. Upload Details
    st.subheader("2. Upload Details")
    num_months = max(1, round(((max_dt - min_dt).days + 1) / 30.44))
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
