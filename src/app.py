import gc
import time
import streamlit as st

from ui.page1_upload import render_page1
from ui.page2_ledger import render_page2

inactivity_timeout_seconds = 300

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
        [data-testid="stHeader"] {visibility: hidden;}
        iframe[height="1"] {display: none !important;}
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
            content: "Limit 10MB per file";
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
        "file_count": 0,
        "error_message": None,
        "timeout_notice": False,
        "home_city": "",
        "home_state": "",
        "ledger_df": None,
        "uploader_key": 0,
        "last_active_ts": time.time(),
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val


def reset_session(timed_out: bool = False):
    next_uploader_key = st.session_state.get("uploader_key", 0) + 1
    for key in list(st.session_state.keys()):
        del st.session_state[key]
    gc.collect()
    init_session()
    st.session_state["uploader_key"] = next_uploader_key
    st.session_state["timeout_notice"] = timed_out


@st.fragment(run_every="30s")
def _inactivity_watchdog():
    last_ts = st.session_state.get("last_active_ts", time.time())
    has_data = (
        st.session_state.get("page") != 1
        or st.session_state.get("ledger_df") is not None
        or st.session_state.get("_cached_normalised_df") is not None
        or st.session_state.get("file_count", 0) > 0
    )
    if has_data and (time.time() - last_ts) >= inactivity_timeout_seconds:
        reset_session(timed_out=True)
        st.rerun(scope="app")


def send_umami_event(event_name: str, count_pageview: bool = False):
    script_url = "https://cloud." + "umami.is" + "/script.js"
    pageview_js = (
        'window.umami.track(props => ({ ...props, url: "/expense-ledger", title: "Personal Smart Expense Ledger" }));'
        if count_pageview
        else ""
    )
    st.iframe(
        f"""
        <script>
            const s = document.createElement("script");
            s.defer = true;
            s.src = "{script_url}";
            s.setAttribute("data-website-id", "e0004fad-b92d-44a8-ab73-9c4a0a096be5");
            s.setAttribute("data-tag", "expense-ledger");
            s.setAttribute("data-auto-track", "false");
            s.onload = () => {{
                if (window.umami) {{
                    {pageview_js}
                    window.umami.track("{event_name}");
                }}
            }};
            document.head.appendChild(s);
        </script>
        """,
        height=1,
    )


init_session()
st.session_state["last_active_ts"] = time.time()
_inactivity_watchdog()

if st.session_state.get("timeout_notice"):
    st.info("Session cleared automatically after 5 minutes of inactivity for your privacy.")
    st.session_state["timeout_notice"] = False

if st.session_state["page"] == 1:
    render_page1(reset_callback=reset_session)
else:
    render_page2(reset_callback=reset_session)

is_keepalive = st.query_params.get("keepalive") == "1"

if not is_keepalive and "tracked_open" not in st.session_state:
    st.session_state["tracked_open"] = True
    send_umami_event("app_opened", count_pageview=True)

if not is_keepalive and st.session_state["page"] != 1 and "tracked_ledger" not in st.session_state:
    st.session_state["tracked_ledger"] = True
    if st.session_state.get("is_demo"):
        send_umami_event("demo_ledger_viewed")
    else:
        send_umami_event("real_ledger_generated")

