import streamlit as st

from core.sample_data import load_demo_dataset
from core.validator import validate_uploaded_files
from ui.components import render_floating_error, render_footer, render_header

def render_page1():
    render_header(
        "Combine and analyse transactions across multiple credit and debit cards in one unified ledger."
    )

    if st.session_state.get("error_message"):
        render_floating_error()

    st.info(
        "**Privacy note:** The app collects no personal data. Everything stays in the browser and clears on refresh or close."
    )

    st.write("")
    col_demo, col_upload = st.columns(2, gap="large")

    with col_demo:
        with st.container(border=True):
            st.subheader("Explore Sample")
            st.write("View a pre-loaded multi-card expense ledger immediately.")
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

    with col_upload:
        with st.container(border=True):
            st.subheader("Upload")
            st.write(
                "Credit or debit card transactions only (one or multiple .csv files, up to 12 months)."
            )
            uploader_key = f"csv_uploader_{st.session_state.get('uploader_key', 0)}"
            uploaded_files = st.file_uploader(
                "Upload CSV files",
                type=None,
                accept_multiple_files=True,
                key=uploader_key,
                label_visibility="collapsed",
            )
            if uploaded_files and not st.session_state.get("error_message"):
                is_valid, result = validate_uploaded_files(uploaded_files)
                if not is_valid:
                    st.session_state["error_message"] = result
                    st.rerun()
                else:
                    st.session_state["is_demo"] = False
                    st.session_state["ledger_df"] = None
                    st.session_state.pop("demo_previews", None)
                    st.session_state["raw_dfs"] = result
                    st.session_state["file_count"] = len(uploaded_files)
                    st.session_state["page"] = 2
                    st.rerun()


    st.write("")
    with st.container(border=True):
        st.markdown(
            "**To get transactions:** Open each credit or debit card portal, select transactions, "
            "choose a date range (up to 12 months), and download as CSV. Upload one or multiple files together."
        )

    render_footer()
