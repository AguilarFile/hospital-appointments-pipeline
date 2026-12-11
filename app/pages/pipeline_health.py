import pandas as pd
import streamlit as st

import warehouse

FINAL_TASK = "BUILD_MARTS"
FAILED_STATES = {"FAILED", "FAILED_AND_AUTO_SUSPENDED"}
STATE_LABELS = {
    "SUCCEEDED": "✅ Succeeded",
    "FAILED": "❌ Failed",
    "FAILED_AND_AUTO_SUSPENDED": "❌ Failed, task suspended",
    "CANCELLED": "⛔ Cancelled",
    "SKIPPED": "⏭️ Skipped, no new data",
    "EXECUTING": "⏳ Running",
    "SCHEDULED": "🕒 Scheduled",
}


def main() -> None:
    st.title("Pipeline health")
    st.caption(
        "How fresh the data is and how the Snowflake Tasks have run. "
        "Refreshes every few minutes. Times in UTC."
    )
    tables = warehouse.table_status()
    runs = warehouse.task_runs()
    show_headline(tables, runs)
    show_task_runs(runs)
    show_table_status(tables)


def show_headline(tables: pd.DataFrame, runs: pd.DataFrame) -> None:
    failures = runs[runs["state"].isin(FAILED_STATES)]
    if not failures.empty:
        st.error(
            f"{len(failures)} task run(s) failed in the last {warehouse.TASK_HISTORY_HOURS} hours.",
            icon=":material/error:",
        )
    last_load = tables.loc[tables["layer"] == "RAW", "last_loaded_at"].max()
    last_build = runs.loc[
        (runs["task"] == FINAL_TASK) & (runs["state"] == "SUCCEEDED"), "completed_time"
    ].max()
    load_column, build_column, failure_column = st.columns(3)
    load_column.metric(
        "Last raw load",
        time_ago(last_load),
        help=f"Newest row in the RAW tables: {timestamp(last_load)}.",
        border=True,
    )
    build_column.metric(
        "Last full pipeline run",
        time_ago(last_build),
        help=f"Last time {FINAL_TASK}, the final Task, succeeded: {timestamp(last_build)}.",
        border=True,
    )
    failure_column.metric(
        f"Failed runs, last {warehouse.TASK_HISTORY_HOURS} hours",
        len(failures),
        border=True,
    )


def show_task_runs(runs: pd.DataFrame) -> None:
    st.subheader("Task runs")
    hide_skipped = st.toggle(
        "Hide skipped runs",
        value=True,
        help="The first Task checks for new data every 5 minutes and skips the run when there is none.",
    )
    shown = runs[runs["state"] != "SKIPPED"] if hide_skipped else runs
    if shown.empty:
        st.info(
            f"No task runs in the last {warehouse.TASK_HISTORY_HOURS} hours. "
            "Check that the Tasks are resumed."
        )
        return
    st.dataframe(
        shown.assign(state=shown["state"].map(STATE_LABELS).fillna(shown["state"])),
        hide_index=True,
        width="stretch",
        column_config={
            "task": "Task",
            "state": "Result",
            "scheduled_time": st.column_config.DatetimeColumn("Scheduled", format="YYYY-MM-DD HH:mm"),
            "completed_time": st.column_config.DatetimeColumn("Finished", format="YYYY-MM-DD HH:mm"),
            "duration_seconds": st.column_config.NumberColumn("Seconds", format="%d"),
            "error_message": "Error",
        },
    )


def show_table_status(tables: pd.DataFrame) -> None:
    st.subheader("Rows per table")
    st.caption("MARTS tables are rebuilt in full on each run, so they have no load time of their own.")
    st.dataframe(
        tables,
        hide_index=True,
        width="stretch",
        column_config={
            "layer": "Layer",
            "table_name": "Table",
            "row_count": st.column_config.NumberColumn("Rows", format="localized"),
            "last_loaded_at": st.column_config.DatetimeColumn(
                "Newest row loaded", format="YYYY-MM-DD HH:mm"
            ),
        },
    )


def time_ago(moment: pd.Timestamp) -> str:
    if pd.isna(moment):
        return "Not yet"
    minutes = int((pd.Timestamp.now(tz="UTC") - moment).total_seconds() // 60)
    if minutes < 1:
        return "Just now"
    if minutes < 60:
        return f"{minutes} min ago"
    if minutes < 48 * 60:
        return f"{minutes // 60} h ago"
    return f"{minutes // (24 * 60)} days ago"


def timestamp(moment: pd.Timestamp) -> str:
    return "none yet" if pd.isna(moment) else f"{moment:%Y-%m-%d %H:%M %Z}"


main()
