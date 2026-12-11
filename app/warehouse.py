import json
from dataclasses import dataclass
from datetime import date

import pandas as pd
import streamlit as st

INSIGHTS_TTL = "10m"
HEALTH_TTL = "2m"
TASK_HISTORY_HOURS = 24

APPOINTMENTS_IN_SCOPE = """
WITH APPOINTMENTS AS (
    SELECT FACT.*, SCHEDULED.FULL_DATE AS SCHEDULED_DATE
    FROM HOSPITAL.MARTS.FACT_APPOINTMENTS AS FACT
    JOIN HOSPITAL.MARTS.DIM_DATE AS SCHEDULED ON FACT.SCHEDULED_DATE_KEY = SCHEDULED.DATE_KEY
    WHERE SCHEDULED.FULL_DATE BETWEEN ? AND ?
        AND ARRAY_CONTAINS(FACT.APPOINTMENT_TYPE::VARIANT, PARSE_JSON(?))
)
"""


@dataclass(frozen=True, slots=True)
class DateBounds:
    first: date
    last: date


@dataclass(frozen=True, slots=True)
class AppointmentScope:
    start: date
    end: date
    appointment_types: tuple[str, ...]

    @property
    def params(self) -> list[date | str]:
        return [self.start, self.end, json.dumps(self.appointment_types)]


@dataclass(frozen=True, slots=True)
class AppointmentSummary:
    appointments: int
    no_show_rate: float | None
    cancellation_rate: float | None
    median_lead_time_days: float | None


def scheduled_date_bounds() -> DateBounds:
    row = query(
        """
        SELECT MIN(SCHEDULED.FULL_DATE) AS FIRST_DATE, MAX(SCHEDULED.FULL_DATE) AS LAST_DATE
        FROM HOSPITAL.MARTS.FACT_APPOINTMENTS AS FACT
        JOIN HOSPITAL.MARTS.DIM_DATE AS SCHEDULED ON FACT.SCHEDULED_DATE_KEY = SCHEDULED.DATE_KEY
        """,
        ttl=INSIGHTS_TTL,
    ).iloc[0]
    return DateBounds(first=row["first_date"], last=row["last_date"])


def appointment_types() -> list[str]:
    return query(
        """
        SELECT DISTINCT APPOINTMENT_TYPE
        FROM HOSPITAL.MARTS.FACT_APPOINTMENTS
        WHERE APPOINTMENT_TYPE IS NOT NULL
        ORDER BY APPOINTMENT_TYPE
        """,
        ttl=INSIGHTS_TTL,
    )["appointment_type"].tolist()


def appointment_summary(scope: AppointmentScope) -> AppointmentSummary:
    row = query(
        f"""
        {APPOINTMENTS_IN_SCOPE}
        SELECT
            COUNT(*) AS APPOINTMENTS,
            (COUNT_IF(IS_NO_SHOW)
                / NULLIF(COUNT_IF(STATUS IN ('completed', 'no_show')), 0))::FLOAT AS NO_SHOW_RATE,
            (COUNT_IF(STATUS = 'cancelled') / NULLIF(COUNT(*), 0))::FLOAT AS CANCELLATION_RATE,
            MEDIAN(LEAD_TIME_DAYS)::FLOAT AS MEDIAN_LEAD_TIME_DAYS
        FROM APPOINTMENTS
        """,
        scope.params,
        ttl=INSIGHTS_TTL,
    ).iloc[0]
    return AppointmentSummary(
        appointments=int(row["appointments"]),
        no_show_rate=optional_float(row["no_show_rate"]),
        cancellation_rate=optional_float(row["cancellation_rate"]),
        median_lead_time_days=optional_float(row["median_lead_time_days"]),
    )


def weekly_volume_by_status(scope: AppointmentScope) -> pd.DataFrame:
    return query(
        f"""
        {APPOINTMENTS_IN_SCOPE}
        SELECT
            DATE_TRUNC(WEEK, SCHEDULED_DATE)::TIMESTAMP_NTZ AS WEEK_START,
            STATUS,
            COUNT(*) AS APPOINTMENTS
        FROM APPOINTMENTS
        GROUP BY ALL
        ORDER BY WEEK_START, STATUS
        """,
        scope.params,
        ttl=INSIGHTS_TTL,
    )


def no_show_rate_by_clinic(scope: AppointmentScope, min_visits: int, limit: int) -> pd.DataFrame:
    return query(
        f"""
        {APPOINTMENTS_IN_SCOPE}
        SELECT
            CLINIC.CLINIC_ID,
            INITCAP(CLINIC.NAME) || ', ' || INITCAP(CLINIC.CITY) AS CLINIC,
            COUNT(*) AS VISITS,
            COUNT_IF(APPOINTMENTS.IS_NO_SHOW) AS NO_SHOWS,
            (NO_SHOWS / VISITS)::FLOAT AS NO_SHOW_RATE
        FROM APPOINTMENTS
        JOIN HOSPITAL.MARTS.DIM_CLINIC AS CLINIC ON APPOINTMENTS.CLINIC_ID = CLINIC.CLINIC_ID
        WHERE APPOINTMENTS.STATUS IN ('completed', 'no_show')
        GROUP BY CLINIC.CLINIC_ID, CLINIC.NAME, CLINIC.CITY
        HAVING VISITS >= ?
        ORDER BY NO_SHOW_RATE DESC, VISITS DESC
        LIMIT ?
        """,
        [*scope.params, min_visits, limit],
        ttl=INSIGHTS_TTL,
    )


def lead_time_by_type(scope: AppointmentScope) -> pd.DataFrame:
    return query(
        f"""
        {APPOINTMENTS_IN_SCOPE}
        SELECT
            INITCAP(APPOINTMENT_TYPE) AS APPOINTMENT_TYPE,
            COUNT(*) AS APPOINTMENTS,
            PERCENTILE_CONT(0.25) WITHIN GROUP (ORDER BY LEAD_TIME_DAYS)::FLOAT AS P25_DAYS,
            MEDIAN(LEAD_TIME_DAYS)::FLOAT AS MEDIAN_DAYS,
            PERCENTILE_CONT(0.75) WITHIN GROUP (ORDER BY LEAD_TIME_DAYS)::FLOAT AS P75_DAYS
        FROM APPOINTMENTS
        GROUP BY ALL
        ORDER BY MEDIAN_DAYS DESC
        """,
        scope.params,
        ttl=INSIGHTS_TTL,
    )


def table_status() -> pd.DataFrame:
    return query(
        "SELECT LAYER, TABLE_NAME, ROW_COUNT, LAST_LOADED_AT FROM HOSPITAL.PIPELINE.TABLE_STATUS",
        ttl=HEALTH_TTL,
    )


def task_runs() -> pd.DataFrame:
    return query(
        """
        SELECT
            NAME AS TASK,
            STATE,
            SCHEDULED_TIME,
            COMPLETED_TIME,
            DATEDIFF(SECOND, QUERY_START_TIME, COMPLETED_TIME) AS DURATION_SECONDS,
            ERROR_MESSAGE
        FROM TABLE(HOSPITAL.INFORMATION_SCHEMA.TASK_HISTORY(
            SCHEDULED_TIME_RANGE_START => DATEADD(HOUR, ?, CURRENT_TIMESTAMP()),
            RESULT_LIMIT => 10000
        ))
        WHERE DATABASE_NAME = 'HOSPITAL' AND SCHEMA_NAME = 'PIPELINE'
        ORDER BY SCHEDULED_TIME DESC
        """,
        [-TASK_HISTORY_HOURS],
        ttl=HEALTH_TTL,
    )


def query(sql: str, params: list | None = None, *, ttl: str) -> pd.DataFrame:
    connection = st.connection("snowflake")
    return connection.query(sql, params=params, ttl=ttl).rename(columns=str.lower)


def optional_float(value: object) -> float | None:
    return None if pd.isna(value) else float(value)
