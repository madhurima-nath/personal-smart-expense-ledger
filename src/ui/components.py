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


def render_floating_error():
    """Displays a floating curved red error box over a dimmed background when triggered."""
    error_msg = st.session_state.get("error_message")
    if not error_msg:
        return

    st.markdown(
        f"""
        <div style="
            position: fixed;
            top: 0; left: 0; width: 100vw; height: 100vh;
            background-color: rgba(15, 23, 42, 0.55);
            z-index: 9998;
            display: flex;
            align-items: center;
            justify-content: center;
        ">
            <div style="
                background-color: #FEF2F2;
                border: 2px solid #DC2626;
                border-radius: 16px;
                padding: 28px 32px;
                max-width: 520px;
                width: 90%;
                box-shadow: 0 20px 25px -5px rgba(0, 0, 0, 0.25);
                text-align: center;
                z-index: 9999;
            ">
                <h3 style="color: #991B1B; margin-top: 0; margin-bottom: 12px;">Upload Rejected</h3>
                <p style="color: #7F1D1D; font-size: 1rem; line-height: 1.5; margin-bottom: 20px;">
                    {error_msg}
                </p>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    col1, col2, col3 = st.columns([2, 1, 2])
    with col2:
        if st.button("Fix / Re-upload", type="primary", use_container_width=True):
            st.session_state["error_message"] = None
            st.rerun()
