import altair as alt
import pandas as pd
import streamlit as st

import charts
import warehouse
from warehouse import AppointmentScope, AppointmentSummary

CLINIC_LIMIT = 15
DEFAULT_MIN_VISITS = 50
NO_VALUE = "—"


def main() -> None:
    st.title("Appointment insights")
    st.caption(
        "Fully synthetic data made with Synthea. Appointments are grouped by the date they are "
        "scheduled for, in UTC, so the range runs into the future."
    )
    scope = select_scope()
    summary = warehouse.appointment_summary(scope)
    if summary.appointments == 0:
        st.info("No appointments match these filters.")
        return
    show_summary(summary)
    show_weekly_volume(scope)
    clinic_column, lead_time_column = st.columns(2, gap="large")
    with clinic_column:
        show_no_show_rate_by_clinic(scope, summary.no_show_rate)
    with lead_time_column:
        show_lead_time(scope)


def select_scope() -> AppointmentScope:
    bounds = warehouse.scheduled_date_bounds()
    types = warehouse.appointment_types()
    date_column, type_column = st.columns(2)
    dates = date_column.date_input(
        "Scheduled between",
        value=(bounds.first, bounds.last),
        min_value=bounds.first,
        max_value=bounds.last,
    )
    selected_types = type_column.multiselect(
        "Appointment types", types, default=types, format_func=str.capitalize
    )
    if len(dates) != 2:
        st.info("Pick an end date.")
        st.stop()
    if not selected_types:
        st.info("Pick at least one appointment type.")
        st.stop()
    start, end = dates
    return AppointmentScope(start=start, end=end, appointment_types=tuple(selected_types))


def show_summary(summary: AppointmentSummary) -> None:
    appointments, no_shows, cancellations, lead_time = st.columns(4)
    appointments.metric("Appointments", f"{summary.appointments:,}", border=True)
    no_shows.metric(
        "No-show rate",
        percent(summary.no_show_rate),
        help="No-shows out of the visits that were due: completed plus no-show.",
        border=True,
    )
    cancellations.metric(
        "Cancellation rate",
        percent(summary.cancellation_rate),
        help="Cancelled out of all appointments.",
        border=True,
    )
    lead_time.metric(
        "Median lead time",
        NO_VALUE if summary.median_lead_time_days is None else f"{summary.median_lead_time_days:.0f} days",
        help="Days between booking an appointment and the date it is scheduled for.",
        border=True,
    )


def show_weekly_volume(scope: AppointmentScope) -> None:
    st.subheader("Appointments per week")
    volume = charts.with_status_labels(warehouse.weekly_volume_by_status(scope))
    show_chart(
        charts.weekly_volume(volume),
        volume,
        {
            "week_start": st.column_config.DateColumn("Week of"),
            "status": "Status",
            "appointments": st.column_config.NumberColumn("Appointments", format="localized"),
        },
    )


def show_no_show_rate_by_clinic(scope: AppointmentScope, overall_rate: float | None) -> None:
    st.subheader("No-show rate by clinic")
    min_visits = st.slider(
        "Only clinics with at least this many visits due",
        min_value=10,
        max_value=200,
        value=DEFAULT_MIN_VISITS,
        step=10,
        help="Small clinics have rates that swing a lot by chance.",
    )
    rates = warehouse.no_show_rate_by_clinic(scope, min_visits, CLINIC_LIMIT)
    if rates.empty:
        st.info(f"No clinic has {min_visits} or more visits due in this range.")
        return
    st.caption(
        f"The {CLINIC_LIMIT} clinics with the highest rate. "
        f"The dashed line is the rate across all clinics: {percent(overall_rate)}."
    )
    show_chart(
        charts.no_show_rate_by_clinic(rates, overall_rate),
        rates,
        {
            "clinic_id": None,
            "clinic": "Clinic",
            "visits": st.column_config.NumberColumn("Visits due", format="localized"),
            "no_shows": st.column_config.NumberColumn("No-shows", format="localized"),
            "no_show_rate": st.column_config.NumberColumn("No-show rate", format="percent"),
        },
    )


def show_lead_time(scope: AppointmentScope) -> None:
    st.subheader("Lead time by appointment type")
    st.caption("Median days between booking and the scheduled date. Hover for the middle half.")
    lead_times = warehouse.lead_time_by_type(scope)
    show_chart(
        charts.lead_time_by_type(lead_times),
        lead_times,
        {
            "appointment_type": "Type",
            "appointments": st.column_config.NumberColumn("Appointments", format="localized"),
            "p25_days": st.column_config.NumberColumn("25th percentile (days)", format="%.0f"),
            "median_days": st.column_config.NumberColumn("Median (days)", format="%.0f"),
            "p75_days": st.column_config.NumberColumn("75th percentile (days)", format="%.0f"),
        },
    )


def show_chart(chart: alt.TopLevelMixin, data: pd.DataFrame, columns: dict) -> None:
    st.altair_chart(chart, width="stretch")
    with st.expander("Show data"):
        st.dataframe(data, hide_index=True, column_config=columns, width="stretch")


def percent(rate: float | None) -> str:
    return NO_VALUE if rate is None else f"{rate:.1%}"


main()
