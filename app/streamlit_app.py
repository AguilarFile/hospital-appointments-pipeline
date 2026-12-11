import streamlit as st

st.set_page_config(
    page_title="Hospital appointments",
    page_icon=":material/local_hospital:",
    layout="wide",
)

st.navigation(
    [
        st.Page("pages/insights.py", title="Appointment insights", icon=":material/insights:"),
        st.Page("pages/pipeline_health.py", title="Pipeline health", icon=":material/monitor_heart:"),
    ]
).run()
