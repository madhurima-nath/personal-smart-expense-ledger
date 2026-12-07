import streamlit as st
import streamlit.components.v1 as components

from ui.page1_upload import render_page1
from ui.page2_ledger import render_page2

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
        [data-testid="stHeaderActionElements"] {display: none !important;}
        .block-container {
            padding-top: 1.5rem;
            padding-bottom: 2rem;
            padding-left: 3rem;
            padding-right: 3rem;
            max-width: 1450px;
        }
        [data-testid="stMetricValue"] {
            font-size: 1.85rem;
            font-weight: 600;
        }
        [data-testid="stMetricLabel"] {
            font-size: 0.95rem;
            font-weight: 500;
        }
        [data-testid="stFileUploaderDropzone"] {
            padding: 0.45rem 0.75rem !important;
            min-height: unset !important;
        }
        [data-testid="stFileUploaderDropzoneInstructions"] span,
        [data-testid="stFileUploaderDropzoneInstructions"] small {
            display: none !important;
        }
        [data-testid="stFileUploaderDropzoneInstructions"] div::after {
            content: "Limit 10MB per file • CSV";
            font-size: 0.8rem;
            color: #64748B;
            display: block;
        }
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
        "ledger_df": None,
        "uploader_key": 0,
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val


def reset_session():
    next_uploader_key = st.session_state.get("uploader_key", 0) + 1
    for key in list(st.session_state.keys()):
        del st.session_state[key]
    init_session()
    st.session_state["uploader_key"] = next_uploader_key


init_session()

if "umami_tracked" not in st.session_state:
    st.session_state["umami_tracked"] = True
    components.html(
        """
        <script defer src="https://cloud.umami.is/script.js"
                data-website-id="e0004fad-b92d-44a8-ab73-9c4a0a096be5"
                data-tag="expense-ledger"></script>
        """,
        height=0,
    )


if st.session_state["page"] == 1:
    render_page1(reset_callback=reset_session)
else:
    render_page2(reset_callback=reset_session)
