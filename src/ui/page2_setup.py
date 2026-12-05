import pandas as pd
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


def render_page2(reset_callback):
    render_header()

    st.markdown("<span style='color: #DC2626; font-weight: bold;'>* Required</span>", unsafe_allow_html=True)

    # 1. Location
    st.subheader("1. Location")
    col_city, col_state = st.columns(2)
    with col_city:
        st.markdown("City <span style='color: #DC2626;'>*</span>", unsafe_allow_html=True)
        city = st.text_input(
            "City",
            value=st.session_state["home_city"],
            placeholder="e.g. Columbus",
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

    st.session_state["home_city"] = city.strip()
    st.session_state["home_state"] = state

    # 2. Quick Question
    st.subheader("2. Quick Question")
    has_trips = st.radio(
        "Any trips/vacation expenses?",
        options=["No", "Yes"],
        index=0 if st.session_state["has_trips"] == "No" else 1,
        horizontal=True,
    )
    st.session_state["has_trips"] = has_trips

    normalised_df = normalise_ledgers(st.session_state["raw_dfs"])
    min_dt = normalised_df["Date"].min().date()
    max_dt = normalised_df["Date"].max().date()

    user_trip_ranges = []
    if has_trips == "Yes":
        trip_dates = st.date_input(
            "Select or type trip date range",
            value=(min_dt, min_dt),
            min_value=min_dt,
            max_value=max_dt,
        )
        if isinstance(trip_dates, tuple) and len(trip_dates) == 2:
            user_trip_ranges.append((pd.Timestamp(trip_dates[0]), pd.Timestamp(trip_dates[1])))

    preview_df = categorise_transactions(
        normalised_df,
        home_city=st.session_state["home_city"],
        home_state=st.session_state["home_state"],
        user_trip_ranges=user_trip_ranges,
    )

    # 3. Quick Summary
    st.subheader("3. Quick Summary")
    num_months = max(1, round(((max_dt - min_dt).days + 1) / 30.44))
    with st.container(border=True):
        st.write(f"**Files uploaded:** {st.session_state['file_count']} files")
        st.write(f"**Date range:** {min_dt.strftime('%d %b %Y')} to {max_dt.strftime('%d %b %Y')} ({num_months} months)")

        trip_rows = preview_df[preview_df["Category"] == "Travel & Trips"]
        st.write("**Trips / Bookings / Vacation:**")
        if trip_rows.empty:
            st.write("No trip dates or advance travel bookings identified.")
        else:
            for _, row in trip_rows.sort_values("Date").iterrows():
                st.write(f"- {row['Date'].strftime('%d %b %Y')}: {row['Description']} (${row['Amount']:,.2f})")

    st.write("")
    col_left, _, col_right = st.columns([1, 2, 1])
    with col_left:
        if st.button("Start Over", use_container_width=True):
            reset_callback()
            st.rerun()

    with col_right:
        ready = bool(st.session_state["home_city"]) and bool(st.session_state["home_state"])
        if st.button("Generate Ledger", type="primary", disabled=not ready, use_container_width=True):
            st.session_state["ledger_df"] = preview_df
            st.session_state["page"] = 3
            st.rerun()

    render_footer()
