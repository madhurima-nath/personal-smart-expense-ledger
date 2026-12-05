import streamlit as st

from ui.page1_upload import render_page1
from ui.page2_setup import render_page2
from ui.page3_ledger import render_page3

st.set_page_config(
    page_title="Personal Smart Expense Ledger",
    layout="wide",
    initial_sidebar_state="collapsed",
)

st.markdown(
    """
    <style>
        #MainMenu {visibility: hidden;}
        footer {visibility: hidden;}
        header {visibility: hidden;}
        .block-container {padding-top: 2rem; padding-bottom: 2rem; max-width: 1100px;}
    </style>
    """,
    unsafe_allow_html=True,
)


def init_session():
    defaults = {
        "page": 1,
        "is_demo": False,
        "raw_dfs": [],
        "file_count": 0,
        "error_message": None,
        "home_city": "",
        "home_state": "",
        "has_trips": "No",
        "trip_ranges": [],
        "ledger_df": None,
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val


def reset_session():
    for key in list(st.session_state.keys()):
        del st.session_state[key]
    init_session()


init_session()

if st.session_state["page"] == 1:
    render_page1()
elif st.session_state["page"] == 2:
    render_page2(reset_callback=reset_session)
elif st.session_state["page"] == 3:
    render_page3(reset_callback=reset_session)
