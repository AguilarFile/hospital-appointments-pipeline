import json
from dataclasses import dataclass

import altair as alt
import pandas as pd
import streamlit as st

STATUS_LABELS = {
    "completed": "Completed",
    "no_show": "No-show",
    "cancelled": "Cancelled",
    "scheduled": "Scheduled",
}
BAR_STEP = 26


@dataclass(frozen=True, slots=True)
class Palette:
    series: tuple[str, str, str, str]
    surface: str
    ink: str


LIGHT = Palette(
    series=("#257de0", "#f47230", "#00b894", "#f2a600"),
    surface="#ffffff",
    ink="#666666",
)
DARK = Palette(
    series=("#338ced", "#e76624", "#00a888", "#d28e05"),
    surface="#0e1117",
    ink="#9c9c9c",
)


def with_status_labels(volume: pd.DataFrame) -> pd.DataFrame:
    return volume.assign(status=volume["status"].map(STATUS_LABELS).fillna(volume["status"]))


def weekly_volume(volume: pd.DataFrame) -> alt.Chart:
    palette = current_palette()
    ranks = {label: rank for rank, label in enumerate(STATUS_LABELS.values())}
    return (
        alt.Chart(volume.assign(status_rank=volume["status"].map(ranks)))
        .mark_bar(stroke=palette.surface, strokeWidth=1)
        .encode(
            x=alt.X("week_start:T", title=None, axis=alt.Axis(format="%b %Y")),
            y=alt.Y("sum(appointments):Q", title="Appointments"),
            color=alt.Color(
                "status:N",
                title=None,
                scale=alt.Scale(domain=list(STATUS_LABELS.values()), range=list(palette.series)),
                legend=alt.Legend(orient="top"),
            ),
            order=alt.Order("status_rank:Q"),
            tooltip=[
                alt.Tooltip("week_start:T", title="Week of", format="%b %d, %Y"),
                alt.Tooltip("status:N", title="Status"),
                alt.Tooltip("appointments:Q", title="Appointments", format=","),
            ],
        )
        .properties(height=320)
    )


def no_show_rate_by_clinic(rates: pd.DataFrame, overall_rate: float | None) -> alt.LayerChart:
    palette = current_palette()
    clinic_names = json.dumps(dict(zip(rates["clinic_id"], rates["clinic"])))
    bars = (
        alt.Chart(rates)
        .mark_bar(color=palette.series[0], cornerRadiusEnd=4)
        .encode(
            x=alt.X("no_show_rate:Q", title="No-show rate", axis=alt.Axis(format="%")),
            y=alt.Y(
                "clinic_id:N",
                title=None,
                sort="-x",
                axis=alt.Axis(labelExpr=f"{clinic_names}[datum.value]", labelLimit=260),
            ),
            tooltip=[
                alt.Tooltip("clinic:N", title="Clinic"),
                alt.Tooltip("visits:Q", title="Visits due", format=","),
                alt.Tooltip("no_shows:Q", title="No-shows", format=","),
                alt.Tooltip("no_show_rate:Q", title="No-show rate", format=".1%"),
            ],
        )
    )
    layers = [bars]
    if overall_rate is not None:
        layers.append(
            alt.Chart(pd.DataFrame({"rate": [overall_rate]}))
            .mark_rule(color=palette.ink, strokeDash=[4, 4], strokeWidth=2)
            .encode(
                x="rate:Q",
                tooltip=alt.Tooltip("rate:Q", title="All clinics in range", format=".1%"),
            )
        )
    return alt.layer(*layers).properties(height=alt.Step(BAR_STEP))


def lead_time_by_type(lead_times: pd.DataFrame) -> alt.LayerChart:
    palette = current_palette()
    base = alt.Chart(lead_times).encode(
        x=alt.X("median_days:Q", title="Median days from booking to visit"),
        y=alt.Y("appointment_type:N", title=None, sort="-x"),
        tooltip=[
            alt.Tooltip("appointment_type:N", title="Type"),
            alt.Tooltip("appointments:Q", title="Appointments", format=","),
            alt.Tooltip("p25_days:Q", title="25th percentile (days)", format=".0f"),
            alt.Tooltip("median_days:Q", title="Median (days)", format=".0f"),
            alt.Tooltip("p75_days:Q", title="75th percentile (days)", format=".0f"),
        ],
    )
    bars = base.mark_bar(color=palette.series[0], cornerRadiusEnd=4)
    labels = base.mark_text(align="left", dx=6, color=palette.ink).encode(
        text=alt.Text("median_days:Q", format=".0f")
    )
    return alt.layer(bars, labels).properties(height=alt.Step(BAR_STEP * 2))


def current_palette() -> Palette:
    return DARK if st.context.theme.type == "dark" else LIGHT
