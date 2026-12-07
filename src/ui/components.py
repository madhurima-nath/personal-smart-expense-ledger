from datetime import datetime
import streamlit as st

github_url = "https://github.com/madhurima-nath/personal-smart-expense-ledger"
owner_name = "Madhurima Nath"

def render_header(subtitle: str = ""):
    st.title("Personal Smart Expense Ledger")
    if subtitle:
        st.caption(subtitle)

def render_footer():
    current_year = datetime.now().year
    st.markdown("---")
    st.markdown(
        f"<div style='text-align: center; font-size: 0.9rem;'>"
        f"<a href='{github_url}' target='_blank'>GitHub</a> &middot; "
        f"&copy; {current_year} {owner_name}. All rights reserved."
        f"</div>",
        unsafe_allow_html=True,
    )

@st.dialog("Upload Rejected")
def _error_dialog(error_msg: str):
    st.markdown(
        f"""
        <div style="
            background-color: #FEF2F2;
            border: 2px solid #DC2626;
            border-radius: 12px;
            padding: 18px 20px;
            color: #7F1D1D;
            font-size: 1rem;
            line-height: 1.5;
            margin-bottom: 16px;
        ">
            {error_msg}
        </div>
        """,
        unsafe_allow_html=True,
    )
    if st.button("Fix / Re-upload", type="primary", use_container_width=True):
        st.session_state["error_message"] = None
        st.session_state["uploader_key"] = st.session_state.get("uploader_key", 0) + 1
        st.session_state["raw_dfs"] = []
        st.session_state["file_count"] = 0
        st.session_state.pop("_last_upload_sig", None)
        st.session_state.pop("_last_upload_valid", None)
        st.session_state.pop("_cached_normalised_df", None)
        st.rerun()


def render_floating_error():
    """Displays a floating curved red error modal over a dimmed background when triggered."""
    error_msg = st.session_state.get("error_message")
    if error_msg:
        _error_dialog(error_msg)
