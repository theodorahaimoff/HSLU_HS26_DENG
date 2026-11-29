"""Streamlit dashboard: weather and train punctuality in the canton of Lucerne.

    streamlit run dashboard/app.py          # on your own machine (venv with dashboard/requirements.txt)
    docker compose --profile dashboard up -d dashboard     # in Docker, http://localhost:8501

Two views (docs/use_case.md, Dashboard):
- Findings: how late and cancelled trains change with weather type and severity, against calm weather;
- Live view: the latest MeteoSwiss measurement at your stop, classified like the pipeline, and the
  historical shares for those conditions. A lookup, not a prediction.
It only reads the curated BigQuery tables (read-only service account, see settings.py).
"""
import streamlit as st

import ui
from settings import SettingsError, get_settings

st.set_page_config(page_title=ui.TITLE, page_icon=str(ui.ICON), layout="wide")
ui.setup()

try:
    get_settings()
except SettingsError as problem:
    st.error(f"The dashboard is not configured yet. {problem}")
    st.stop()

pages = [
    st.Page("views/live_view.py", title="Live view", icon=":material/sensors:", default=True),
    st.Page("views/findings.py", title="Findings", icon=":material/insights:"),
    st.Page("views/about.py", title="About the data", icon=":material/info:"),
]
st.navigation(pages).run()
